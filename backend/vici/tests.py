import json
import tempfile
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import override_settings

from organizations.models import CollectionRecord, Organization, OrgMembership
from organizations.tests import OrgTestBase, client_for, make_user

from .learning import chrf, similar
from .models import OrgLesson, TranslationCorrection
from .tools import run_tool, tools_for


def _resp(stop, content):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0)
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage)


class ViciToolTests(OrgTestBase):
    def setUp(self):
        super().setUp()
        CollectionRecord.objects.create(
            organization=self.org, centre=self.centre, outgrower=self.farmer, recorded_by=self.owner,
            crop_name="Maize", weight_kg=400, price_per_kg=1200, net_payable=480000,
        )

    def test_every_tool_runs_for_owner(self):
        for t in tools_for("owner"):
            args = {"batch_code": "TG"} if t["name"] == "get_batch" else {}
            self.assertIsInstance(run_tool(t["name"], args, self.org, "owner"), dict, t["name"])

    def test_viewer_cannot_see_money_or_phones(self):
        names = {t["name"] for t in tools_for("viewer")}
        self.assertNotIn("payout_summary", names)
        with self.assertRaises(PermissionError):
            run_tool("payout_summary", {}, self.org, "viewer")
        farmer = run_tool("find_farmers", {"query": "Nambi"}, self.org, "viewer")["farmers"][0]
        self.assertNotIn("phone", farmer)
        self.assertEqual(farmer["kg_delivered"], 400)
        purchase = run_tool("list_purchases", {}, self.org, "viewer")["purchases"][0]
        self.assertNotIn("net_payable_ugx", purchase)

    def test_accountant_sees_unpaid_balance(self):
        out = run_tool("payout_summary", {}, self.org, "accountant")
        self.assertEqual(out["unpaid_total_ugx"], 480000)


class ViciApiTests(OrgTestBase):
    @override_settings(ANTHROPIC_API_KEY="", SUNBIRD_API_KEY="")
    def test_unconfigured_features_report_cleanly(self):
        self.assertEqual(self.c.get("/api/v1/vici/status/").json()["chat"], False)
        r = self.c.post(f"/api/v1/vici/org/{self.org.slug}/chat/",
                        {"messages": [{"role": "user", "content": "Hello"}]}, format="json")
        self.assertEqual(r.status_code, 503)
        r = self.c.post("/api/v1/vici/translate/", {"texts": ["Hello"], "target": "lg"}, format="json")
        self.assertEqual(r.status_code, 503)

    def test_non_member_gets_404(self):
        r = client_for(make_user("Outsider")).post(
            f"/api/v1/vici/org/{self.org.slug}/chat/", {"messages": [{"role": "user", "content": "Hi"}]}, format="json")
        self.assertEqual(r.status_code, 404)

    @override_settings(ANTHROPIC_API_KEY="test-key")
    def test_chat_runs_tool_loop(self):
        _, viewer = self.add_member("viewer")
        tool_call = SimpleNamespace(type="tool_use", id="t1", name="workspace_overview", input={})
        answer = SimpleNamespace(type="text", text="Mulina abalimi 1.")
        fake = mock.Mock()
        fake.beta.messages.create.side_effect = [_resp("tool_use", [tool_call]), _resp("end_turn", [answer])]
        with mock.patch("vici.agent._client", return_value=fake):
            r = viewer.post(f"/api/v1/vici/org/{self.org.slug}/chat/",
                            {"messages": [{"role": "user", "content": "Abalimi bameka?"}], "lang": "lg"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json(), {"reply": "Mulina abalimi 1.", "tools_used": ["workspace_overview"]})
        sent_tools = {t["name"] for t in fake.beta.messages.create.call_args.kwargs["tools"]}
        self.assertNotIn("payout_summary", sent_tools)
        results = fake.beta.messages.create.call_args.kwargs["messages"][-1]["content"]
        self.assertEqual(results[0]["tool_use_id"], "t1")

    def _chat(self, *responses, **patches):
        fake = mock.Mock()
        fake.beta.messages.create.side_effect = list(responses)
        with mock.patch("vici.agent._client", return_value=fake), mock.patch.multiple("vici.agent", **patches):
            r = self.c.post(f"/api/v1/vici/org/{self.org.slug}/chat/",
                            {"messages": [{"role": "user", "content": "Hello"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json(), fake

    def test_refusal_returns_a_code_the_app_can_translate(self):
        body, _ = self._chat(_resp("refusal", []), MAX_STEPS=6)
        self.assertEqual((body["reply"], body["code"]), ("", "refused"))

    def test_lookup_loop_is_bounded(self):
        call = SimpleNamespace(type="tool_use", id="t1", name="workspace_overview", input={})
        body, fake = self._chat(*[_resp("tool_use", [call])] * 3, MAX_STEPS=2)
        self.assertEqual(body["code"], "too_long")
        self.assertEqual(fake.beta.messages.create.call_count, 2)

    def test_time_budget_stops_new_calls(self):
        body, fake = self._chat(MAX_SECONDS=0)
        self.assertEqual(body["code"], "too_long")
        fake.beta.messages.create.assert_not_called()

    @override_settings(ANTHROPIC_API_KEY="test-key", SUNBIRD_API_KEY="test-key")
    def test_translate_falls_back_to_claude_when_sunbird_fails(self):
        from . import sunbird
        with mock.patch("vici.sunbird.translate", side_effect=sunbird.SunbirdUnavailable("down")), \
                mock.patch("vici.agent.translate", return_value=["Mwasuze mutya"]):
            r = self.c.post("/api/v1/vici/translate/", {"texts": ["Good morning"], "target": "lg"}, format="json")
        self.assertEqual(r.json(), {"translations": ["Mwasuze mutya"], "engine": "claude"})


class LessonTests(OrgTestBase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/v1/vici/org/{self.org.slug}/lessons/"

    def _system_prompt(self):
        fake = mock.Mock()
        fake.beta.messages.create.return_value = _resp("end_turn", [SimpleNamespace(type="text", text="Ok")])
        with mock.patch("vici.agent._client", return_value=fake):
            self.c.post(f"/api/v1/vici/org/{self.org.slug}/chat/",
                        {"messages": [{"role": "user", "content": "Hi"}]}, format="json")
        return fake.beta.messages.create.call_args.kwargs["system"][1]["text"]

    def test_owner_lesson_is_used_in_the_next_answer(self):
        r = self.c.post(self.url, {"text": "A bag of maize is 100 kg"}, format="json")
        self.assertEqual((r.status_code, r.json()["is_active"]), (201, True))
        self.assertIn("A bag of maize is 100 kg", self._system_prompt())

    def test_clerk_lesson_waits_for_approval(self):
        _, clerk = self.add_member("clerk")
        lesson = clerk.post(self.url, {"text": "Kira means Kira Hub", "is_active": True}, format="json").json()
        self.assertFalse(lesson["is_active"])
        self.assertNotIn("Kira Hub", self._system_prompt())
        self.assertEqual(clerk.get(self.url).json(), [])
        self.assertEqual(clerk.post(f"{self.url}{lesson['id']}/approve/").status_code, 403)
        self.assertEqual(clerk.delete(f"{self.url}{lesson['id']}/").status_code, 403)
        self.assertEqual(self.c.post(f"{self.url}{lesson['id']}/approve/").status_code, 200)
        self.assertIn("Kira Hub", self._system_prompt())

    def test_lessons_stay_inside_the_organization(self):
        lesson = OrgLesson.objects.create(organization=self.org, text="Private", is_active=True)
        outsider = make_user("Other Owner")
        other = Organization.objects.create(name="Other Coop", org_type="cooperative", district="Gulu")
        OrgMembership.objects.create(organization=other, user=outsider, role="owner")
        c = client_for(outsider)
        self.assertEqual(c.get(self.url).status_code, 404)
        own = f"/api/v1/vici/org/{other.slug}/lessons/"
        self.assertEqual(c.get(own).json(), [])
        self.assertEqual(c.delete(f"{own}{lesson.id}/").status_code, 404)

    def test_lesson_limit(self):
        OrgLesson.objects.bulk_create(
            OrgLesson(organization=self.org, text=str(i), is_active=True) for i in range(OrgLesson.MAX_ACTIVE))
        self.assertEqual(self.c.post(self.url, {"text": "One more"}, format="json").status_code, 400)


class TranslationLearningTests(OrgTestBase):
    def _correction(self, source, corrected, status="approved", **kw):
        return TranslationCorrection.objects.create(
            source_text=source, corrected_text=corrected, target="lg", status=status, **{"engine": "sunbird", **kw})

    def _translate(self, text):
        return self.c.post("/api/v1/vici/translate/", {"texts": [text], "target": "lg"}, format="json")

    @override_settings(ANTHROPIC_API_KEY="", SUNBIRD_API_KEY="", VICI_LOCAL_URL="")
    def test_correction_is_used_only_after_review(self):
        r = self.c.post("/api/v1/vici/translate/correct/", {
            "source_text": "Call me on 0772 123 456", "target": "lg", "machine_text": "x",
            "corrected_text": "Nkubira ku 0772 123 456", "engine": "sunbird", "status": "approved"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        c = TranslationCorrection.objects.get()
        self.assertEqual((c.status, c.source_text, c.corrected_text),
                         ("pending", "Call me on [phone]", "Nkubira ku [phone]"))
        self.assertEqual(self._translate("Call me on [phone]").status_code, 503)
        TranslationCorrection.objects.update(status="approved")
        self.assertEqual(self._translate("call me  on [phone]").json(),
                         {"translations": ["Nkubira ku [phone]"], "engine": "memory"})

    @override_settings(VICI_LOCAL_URL="http://model/v1", VICI_LOCAL_MODEL="tg")
    def test_local_model_gets_similar_approved_examples(self):
        self._correction("The maize is dry", "Kasooli mukalu")
        self._correction("The maize is wet", "REJECTED", status="rejected")
        resp = mock.Mock(**{"json.return_value": {"choices": [{"message": {"content": " Kasooli mulungi "}}]}})
        with mock.patch("vici.local_model.requests.post", return_value=resp) as post:
            body = self._translate("The maize is good").json()
        self.assertEqual(body, {"translations": ["Kasooli mulungi"], "engine": "local"})
        sent = json.dumps(post.call_args.kwargs["json"], ensure_ascii=False)
        self.assertIn("Kasooli mukalu", sent)
        self.assertNotIn("REJECTED", sent)

    def test_similar_ignores_unrelated_text(self):
        self._correction("Coffee price today", "Bbeeyi y'emmwanyi leero")
        self.assertEqual(similar(["Send the lorry"], "lg"), [])

    def test_chrf(self):
        self.assertAlmostEqual(chrf(["kasooli mukalu"], ["kasooli mukalu"]), 100)
        self.assertEqual(chrf(["zzz"], ["kasooli"]), 0)
        self.assertGreater(chrf(["kasooli mukalu"], ["kasooli mulungi"]), chrf(["emmwanyi"], ["kasooli mulungi"]))

    def test_export_holds_back_test_examples_and_claude_output(self):
        rows = [self._correction(f"Sentence {i}", f"Ssentensi {i}") for i in range(50)]
        self._correction("From Claude", "Okuva ku Claude", engine="claude")
        self._correction("Not reviewed", "Tekikeberddwa", status="pending")
        held = [r for r in rows if r.is_holdout]
        self.assertTrue(held)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "train.jsonl"
            call_command("vici_export", str(path), stdout=StringIO())
            lines = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual(len(lines), 50 - len(held))
        text = json.dumps(lines)
        self.assertNotIn("Claude", text)
        self.assertNotIn("Not reviewed", text)
        self.assertFalse({m["messages"][-1]["content"] for m in lines} & {r.corrected_text for r in held})

    def test_gate_accepts_only_a_better_model(self):
        for i in range(60):
            self._correction(f"Sentence {i}", f"Olulimi {i} lulungi nnyo")
        answers = {"good": lambda t: f"Olulimi {t.split()[1]} lulungi nnyo", "bad": lambda t: "zzz"}
        run = lambda *a: call_command("vici_evaluate", *a, min_examples=5, stdout=StringIO())
        with mock.patch("vici.local_model.translate", side_effect=lambda t, target, model=None: answers[model](t)):
            run("local:good", "local:bad")
            for pair in (("local:bad", "local:good"), ("local:good", "local:good")):
                with self.assertRaises(CommandError):
                    run(*pair)
            with self.assertRaisesMessage(CommandError, "held-back examples"):
                call_command("vici_evaluate", "local:good", "local:bad", min_examples=1000, stdout=StringIO())

    def test_reviewed_sheet_is_remembered_but_not_exported(self):
        row = {"source_text": "Open batches", "target": "lg", "machine_text": "x", "corrected_text": "Ebibinja ebiggule"}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "approved.json"
            path.write_text(json.dumps([row]))
            for _ in range(2):  # loading twice adds nothing new
                call_command("vici_import_reviewed", str(path), stdout=StringIO())
            self.assertEqual(TranslationCorrection.objects.count(), 1)
            self.assertEqual(self._translate("Open batches").json()["engine"], "memory")
            call_command("vici_export", str(path), stdout=StringIO())
            self.assertEqual(path.read_text(), "")
