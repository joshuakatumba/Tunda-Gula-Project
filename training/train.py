#!/usr/bin/env python3
"""
Teach an open Ugandan-language model TundaGula's words. Run on a rented GPU with 24 GB or more.

  On the server:  python manage.py vici_export train.jsonl
  On the GPU:     pip install -r requirements.txt
                  python train.py train.jsonl tundagula-v1
                  vllm serve tundagula-v1 --served-model-name tundagula-v1
  On the server:  set VICI_LOCAL_URL, then
                  python manage.py vici_evaluate local:tundagula-v1 sunbird

Set VICI_LOCAL_MODEL only when vici_evaluate says the new model is better. Records in
train.jsonl were written by people using the app: delete the file from the GPU afterwards.
"""

import argparse
import json
from pathlib import Path

BASE = "Sunbird/Sunflower-Gemma4-E2B"
MIN_EXAMPLES = 500  # fewer than this teaches the model the examples, not the language
# The language part only; hearing and sight are left as they are.
LAYERS = r"(?!.*(?:audio|vision)).*\.layers\.\d+\..*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)"


def load(path):
    """Split each exported conversation so that only the translation is learned, not the question."""
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        messages = json.loads(line)["messages"]
        if messages[-1]["role"] != "assistant" or not messages[-1]["content"].strip():
            raise SystemExit(f"Line {n} has no translation.")
        rows.append({"prompt": messages[:-1], "completion": messages[-1:]})
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("data", help="File written by vici_export")
    p.add_argument("output", help="Folder for the finished model")
    p.add_argument("--base", default=BASE)
    p.add_argument("--revision", default="main", help="Pin a commit of the base model so a run can be repeated")
    p.add_argument("--epochs", type=float, default=3)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--force", action="store_true", help=f"Train on fewer than {MIN_EXAMPLES} examples")
    args = p.parse_args()

    rows = load(args.data)
    if len(rows) < MIN_EXAMPLES and not args.force:
        raise SystemExit(f"{len(rows)} examples; collect at least {MIN_EXAMPLES} reviewed ones first.")

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, EarlyStoppingCallback
    from trl import SFTConfig, SFTTrainer

    if not torch.cuda.is_available():
        raise SystemExit("No GPU found.")
    data = Dataset.from_list(rows).train_test_split(test_size=0.1, seed=7)
    tokenizer = AutoTokenizer.from_pretrained(args.base, revision=args.revision)
    model = AutoModelForCausalLM.from_pretrained(args.base, revision=args.revision, dtype=torch.bfloat16, device_map={"": 0})
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=data["train"],
        eval_dataset=data["test"],
        peft_config=LoraConfig(r=args.rank, lora_alpha=args.rank * 2, lora_dropout=0.05, task_type="CAUSAL_LM", target_modules=LAYERS),
        callbacks=[EarlyStoppingCallback(early_stopping_patience=2)],
        args=SFTConfig(
            output_dir=f"{args.output}-checkpoints", num_train_epochs=args.epochs, learning_rate=1e-4,
            per_device_train_batch_size=8, gradient_accumulation_steps=2, gradient_checkpointing=True, bf16=True,
            max_length=1024, lr_scheduler_type="cosine", warmup_ratio=0.05, logging_steps=10, seed=7,
            eval_strategy="steps", save_strategy="steps", eval_steps=50, save_steps=50, save_total_limit=2,
            load_best_model_at_end=True, metric_for_best_model="eval_loss", report_to="none",
        ),
    )
    trainer.train()
    trainer.model.merge_and_unload().save_pretrained(args.output)
    tokenizer.save_pretrained(args.output)
    print(f"Saved to {args.output}. Test it with vici_evaluate before anyone uses it.")


if __name__ == "__main__":
    main()
