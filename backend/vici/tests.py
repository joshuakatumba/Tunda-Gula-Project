import json
import tempfile
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from organizations.models import PLAN_LIMITS, CollectionRecord, Organization, OrgMembership
from organizations.tests import OrgTestBase, client_for, make_user

from . import actions, sunbird
from .learning import chrf, similar
from .models import OrgLesson, Phrase, TranslationCorrection, in_holdout, text_key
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


@override_settings(ANTHROPIC_API_KEY="test-key", SUNBIRD_API_KEY="", VICI_LOCAL_URL="")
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
        self.assertEqual(r.json(), {"reply": "Mulina abalimi 1.", "tools_used": ["workspace_overview"], "action": None})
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
        with mock.patch("vici.sunbird.translate", side_effect=sunbird.SunbirdUnavailable("down")), \
                mock.patch("vici.agent.translate", return_value=["Mwasuze mutya"]):
            r = self.c.post("/api/v1/vici/translate/", {"texts": ["Good morning"], "target": "lg"}, format="json")
        self.assertEqual(r.json(), {"translations": ["Mwasuze mutya"], "engine": "claude"})


@override_settings(ANTHROPIC_API_KEY="test-key", SUNBIRD_API_KEY="", VICI_LOCAL_URL="")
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

    def test_sunbird_wording_is_exported_only_when_asked_and_never_the_held_back_part(self):
        for i in range(40):
            Phrase.objects.create(source_key=text_key(f"Label {i}"), source_text=f"Label {i}", target="lg", text=f"Akabonero {i}",
                                  engine="sunbird", is_interface=True)
        held = sum(in_holdout(text_key(f"Label {i}")) for i in range(40))
        self.assertGreater(held, 0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "train.jsonl"
            call_command("vici_export", str(path), stdout=StringIO())
            self.assertEqual(path.read_text(), "")
            call_command("vici_export", str(path), include_sunbird=True, stdout=StringIO())
            self.assertEqual(len(path.read_text().splitlines()), 40 - held)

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


SUNBIRD = override_settings(ANTHROPIC_API_KEY="", SUNBIRD_API_KEY="test-key", VICI_LOCAL_URL="")


@SUNBIRD
class PageTranslationTests(OrgTestBase):
    url = "/api/v1/vici/page/"

    def setUp(self):
        super().setUp()
        cache.clear()

    def _page(self, client, texts, target="nyn", **kw):
        return client.post(self.url, {"texts": texts, "target": target, **kw}, format="json")

    def test_visitor_gets_a_page_and_it_is_paid_for_once(self):
        with mock.patch("vici.sunbird.translate", side_effect=lambda t, target, source: f"nyn:{t}") as engine:
            first = self._page(APIClient(), ["Buy produce", "Sell produce"])
            again = self._page(APIClient(), ["Sell produce", "Buy produce"])
        self.assertEqual(first.json()["translations"], ["nyn:Buy produce", "nyn:Sell produce"])
        self.assertEqual(again.json()["translations"], ["nyn:Sell produce", "nyn:Buy produce"])
        self.assertEqual(engine.call_count, 2)

    def test_changed_figures_are_thrown_away(self):
        with mock.patch("vici.sunbird.translate", return_value="Shs 12,000"):
            self.assertEqual(self._page(self.c, ["UGX 1,200"]).json()["translations"], ["UGX 1,200"])

    def test_text_from_inside_an_account_is_not_stored_readable(self):
        with mock.patch("vici.sunbird.translate", return_value="Omuhingi") as engine:
            self._page(self.c, ["Our best farmer"], private=True)
            again = self._page(self.c, ["Our best farmer"], private=True).json()
        self.assertEqual((again["translations"], engine.call_count), (["Omuhingi"], 1))
        self.assertFalse(Phrase.objects.exists())

    def test_engine_failure_keeps_the_original(self):
        with mock.patch("vici.sunbird.translate", side_effect=sunbird.SunbirdUnavailable("down")):
            self.assertEqual(self._page(self.c, ["Hello"]).json(), {"translations": [None]})

    def test_daily_allowance_stops_spending(self):
        with mock.patch("billing.limits.TRANSLATE_DAILY_ANONYMOUS", 10), \
                mock.patch("vici.sunbird.translate", return_value="x") as engine:
            self._page(APIClient(), ["abcdefgh"])
            self.assertEqual(self._page(APIClient(), ["ijklmnop"]).json(), {"translations": [None]})
        self.assertEqual(engine.call_count, 1)

    def test_interface_command_fills_the_phrase_book(self):
        with tempfile.TemporaryDirectory() as d:
            for name, body in {"en": {"a": "Save", "b": "{{n}} farmers"}, "lg": {"a": "Tereka"}, "sw": {}}.items():
                Path(d, f"{name}.json").write_text(json.dumps(body))
            with mock.patch("vici.sunbird.translate", side_effect=lambda t, *a: f"x {t}"):
                call_command("vici_translate_ui", d, "nyn", "lg", stdout=StringIO())
        self.assertEqual(APIClient().get("/api/v1/vici/phrases/nyn/").json(), {"Save": "x Save", "{{n}} farmers": "x {{n}} farmers"})
        self.assertEqual(APIClient().get("/api/v1/vici/phrases/lg/").json(), {"{{n}} farmers": "x {{n}} farmers"})

    @mock.patch("vici.sunbird.speaks", return_value=True)
    def test_languages_offered(self, _):
        codes = [row["code"] for row in APIClient().get("/api/v1/vici/languages/").json()]
        self.assertIn("ach", codes)
        with override_settings(SUNBIRD_API_KEY=""):
            self.assertEqual([r["code"] for r in APIClient().get("/api/v1/vici/languages/").json()], ["en", "lg", "sw"])


class ActionTests(OrgTestBase):
    def _prepare(self, name, args, role="owner"):
        return actions.prepare(name, args, self.org, role)

    def test_purchase_card_can_be_confirmed_as_it_is(self):
        action = self._prepare("prepare_purchase", {"farmer": self.farmer.full_name.split()[0], "crop": "maize",
                                                    "weight_kg": 200, "price_per_kg": 1200})
        self.assertIn(["to_pay", "UGX 240,000"], action["rows"])
        self.assertEqual(CollectionRecord.objects.count(), 0)
        r = self.c.post(f"/api/v1/org/{self.org.slug}/{action['endpoint']}", action["payload"], format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(CollectionRecord.objects.get().net_payable, 240000)

    def test_farmer_and_target_cards_can_be_confirmed(self):
        for name, args in [
            ("prepare_farmer", {"full_name": "Akello Grace", "phone": "0772 555 111"}),
            ("prepare_buying_target", {"crop": "coffee", "target_kg": 20000, "price_per_kg": 9000, "deadline": "2099-01-31"}),
            ("prepare_centre", {"name": "Kira Hub"}),
        ]:
            action = self._prepare(name, args)
            r = self.c.post(f"/api/v1/org/{self.org.slug}/{action['endpoint']}", action["payload"], format="json")
            self.assertEqual(r.status_code, 201, (name, r.content))

    def test_unclear_or_missing_details_are_asked_for(self):
        with self.assertRaisesMessage(actions.NotReady, "No farmer matches"):
            self._prepare("prepare_purchase", {"farmer": "Nobody", "crop": "maize", "weight_kg": 1, "price_per_kg": 1})
        with self.assertRaisesMessage(actions.NotReady, "price_per_kg"):
            self._prepare("prepare_purchase", {"farmer": "x", "crop": "maize", "weight_kg": 1})
        with self.assertRaises(actions.NotReady):
            self._prepare("open_page", {"page": "../admin"})

    def test_roles_and_tenants_are_respected(self):
        with self.assertRaises(PermissionError):
            self._prepare("prepare_purchase", {}, role="viewer")
        other = Organization.objects.create(name="Other Coop", org_type="cooperative", district="Gulu")
        with self.assertRaises(actions.NotReady):
            actions.prepare("prepare_purchase", {"farmer": self.farmer.full_name, "crop": "maize", "weight_kg": 1,
                                                 "price_per_kg": 1}, other, "owner")


@SUNBIRD
class SunbirdConversationTests(OrgTestBase):
    """Vici with only a Sunbird key."""

    def _ask(self, *replies, text="Record 200 kg of maize", lang="en"):
        with mock.patch("vici.sunbird.converse", side_effect=list(replies)) as brain:
            r = self.c.post(f"/api/v1/vici/org/{self.org.slug}/chat/",
                            {"messages": [{"role": "user", "content": text}], "lang": lang, "spoken": True}, format="json")
        return r, brain

    def _purchase(self, **args):
        return json.dumps({"tool": "prepare_purchase", "args": {"farmer": self.farmer.full_name, "crop": "maize", **args}})

    def test_the_code_says_what_was_prepared(self):
        r, brain = self._ask("Sure! " + self._purchase(weight_kg=200, price_per_kg=1200), text="Record 200 kg of maize at 1,200")
        self.assertEqual((r.json()["reply"], r.json()["action"]["what"]), ("Please check the details and confirm.", "purchase"))
        self.assertEqual(brain.call_count, 1)

    def test_a_price_the_user_never_said_is_asked_for(self):
        r, _ = self._ask(self._purchase(weight_kg=200, price_per_kg=4200))
        self.assertEqual((r.json()["reply"], r.json()["action"]), ("Please tell me the price per kilogram.", None))

    def test_a_false_claim_or_invented_figure_is_never_shown(self):
        none = '{"tool": "none", "args": {}}'
        for lie in ("I have recorded the purchase.", "You have 41 farmers."):
            r, _ = self._ask(none, lie, lie, text="Tell me a story")
            self.assertEqual((r.json()["reply"], r.json()["code"]), ("", "empty"))
        r, _ = self._ask(none, "I've saved it.", "Tell me the farmer and the price.", text="Tell me a story")
        self.assertEqual(r.json()["reply"], "Tell me the farmer and the price.")

    def test_what_the_records_say_is_not_a_claim(self):
        from . import small_brain

        records = '{"unpaid_total_ugx": 0, "farmers": 3}'
        for fine in ("We have paid all farmers.", "There are no farmers we are not paying.", "You have 3 farmers."):
            self.assertTrue(small_brain.trustworthy(fine, records), fine)
        for lie in ("I have paid Nakato.", "I've saved it.", "We have just recorded it.", "It is now saved.", "You have 4 farmers."):
            self.assertFalse(small_brain.trustworthy(lie, records), lie)

    def test_unknown_tools_are_refused(self):
        r, _ = self._ask('{"tool": "delete_everything", "args": {}}', "I can help with purchases.", text="Tell me a story")
        self.assertEqual((r.json()["reply"], r.json()["tools_used"]), ("I can help with purchases.", []))

    def test_luganda_is_translated_both_ways(self):
        with mock.patch("vici.sunbird.translate", side_effect=["How many farmers?", "Temuli balimi."]):
            r, brain = self._ask("There are no farmers yet.", text="Abalimi bameka?", lang="lg")
        self.assertEqual((r.json()["reply"], r.json()["question_english"]), ("Temuli balimi.", "How many farmers?"))
        self.assertEqual(r.json()["tools_used"], ["find_farmers"])  # the word reader routed it; no model was asked
        self.assertEqual(brain.call_count, 1)
        self.assertIn("How many farmers?", brain.call_args_list[0].args[0][-1]["content"])

    @override_settings(ANTHROPIC_API_KEY="test-key")
    def test_sunbird_takes_over_when_claude_has_no_credit(self):
        import anthropic

        cache.clear()
        refused = anthropic.BadRequestError("Your credit balance is too low", response=mock.Mock(status_code=400, headers={}), body=None)
        claude = mock.Mock()
        claude.beta.messages.create.side_effect = refused
        with mock.patch("vici.agent._client", return_value=claude):
            for _ in range(2):
                r, _ = self._ask("Hello.", text="Hi")
                self.assertEqual(r.json()["reply"], "Hello.")
        self.assertEqual(claude.beta.messages.create.call_count, 1)  # then Claude rests for a while
        cache.clear()

    def test_monthly_cap_and_refund(self):
        with mock.patch.dict("organizations.models.core.PLAN_LIMITS", {"starter": {**PLAN_LIMITS["starter"], "ai_questions": 1}}):
            with mock.patch("vici.sunbird.converse", side_effect=sunbird.SunbirdUnavailable("down")):
                r = self.c.post(f"/api/v1/vici/org/{self.org.slug}/chat/", {"messages": [{"role": "user", "content": "Hi"}]}, format="json")
                self.assertEqual(r.status_code, 503)  # a failure is not counted
            self.assertEqual(self._ask('{"tool": "none"}', "Ok")[0].status_code, 200)
            r = self._ask('{"tool": "none"}', "Ok")[0]
        self.assertEqual((r.status_code, r.json()["code"], r.json()["metric"]), (403, "plan_limit", "ai_questions"))

    @override_settings(ANTHROPIC_API_KEY="test-key")
    def test_other_languages_cross_through_sunbird(self):
        fake = mock.Mock()
        fake.beta.messages.create.return_value = _resp("end_turn", [SimpleNamespace(type="text", text="You have 1 farmer.")])
        with mock.patch("vici.agent._client", return_value=fake), \
                mock.patch("vici.sunbird.translate", side_effect=["How many farmers?", "Itye ki lupur 1."]):
            body = self.c.post(f"/api/v1/vici/org/{self.org.slug}/chat/",
                               {"messages": [{"role": "user", "content": "Lupur adi?"}], "lang": "ach"}, format="json").json()
        self.assertEqual((body["reply"], body["reply_english"], body["question_english"]),
                         ("Itye ki lupur 1.", "You have 1 farmer.", "How many farmers?"))
        self.assertEqual(fake.beta.messages.create.call_args.kwargs["messages"][0]["content"], "How many farmers?")

    def test_voice_needs_membership_to_use_an_organization(self):
        c = client_for(make_user("Stranger"))
        r = c.post("/api/v1/vici/speak/", {"text": "Hi", "lang": "lg", "org": self.org.slug}, format="json")
        self.assertEqual(r.status_code, 404)


@override_settings(SUNBIRD_API_KEY="secret-key")
class SunbirdSpeechTests(SimpleTestCase):
    def _speak(self, content, kind="audio/wav"):
        resp = mock.Mock(status_code=200, content=content, headers={"Content-Type": kind})
        with mock.patch("vici.sunbird.requests.post", return_value=resp):
            return sunbird.speak("Oli otya", "lg")

    def test_streamed_audio_gets_its_real_length(self):
        head = b"RIFF\xff\xff\xff\xffWAVEfmt \x10\0\0\0" + bytes(16) + b"data\xff\xff\xff\xff"
        audio, kind = self._speak(head + bytes(100))
        self.assertEqual(kind, "audio/wav")
        self.assertEqual((audio[4:8], audio[40:44]), ((136).to_bytes(4, "little"), (100).to_bytes(4, "little")))

    def test_anything_but_audio_is_refused(self):
        for content, kind in ((b"{}", "application/json"), (b"", "audio/wav")):
            with self.assertRaises(sunbird.SunbirdUnavailable):
                self._speak(content, kind)

    def test_waking_happens_once_for_everyone(self):
        cache.clear()
        with mock.patch("vici.sunbird.threading.Thread") as thread:
            sunbird.wake(chat=False)
            sunbird.wake(chat=False)
            self.assertEqual(thread.call_count, 2)
            sunbird.wake(chat=True)
            self.assertEqual(thread.call_count, 3)
        cache.clear()


# ── understanding, the next step, and learning from use ─────────────────────
# Rules (stated as logic, tested below):
#   U1 read(t).intent = i  for every eval case (t, i) in at least 90% of cases, in each of the four languages.
#   U2 normalise(t) fixes known misspellings, elisions (b'emmwanyi) and "kilo 40" without changing numbers.
#   U3 a synonym is used ⇔ its status is approved.
#   N1 next.params.count = the count in the database; next is None when nothing waits.
#   N2 a role that may not see money never gets a money step.
#   L1 asked again in similar words right after an answer ⇒ one REPHRASED miss; text is redacted.
#   L2 vici_improve proposes a phrase only when seen ≥ min_seen, and queues it as pending, never approved.
#   H1 a tool input that breaks its schema is never run: is_error, and nothing is prepared.
#   H2 an answer cut off at max_tokens shows only whole sentences; no tool from that turn runs.

from . import evaluation, nudges, understand  # noqa: E402
from .agent import definitions_for, invalid_input, use_tool  # noqa: E402
from .models import ViciMiss, ViciSynonym  # noqa: E402


class UnderstandTests(OrgTestBase):
    def test_eval_set_is_understood_in_every_language(self):
        allowed = {d["name"] for d in definitions_for("owner")}
        results = [evaluation.offline(c, allowed) for c in evaluation.load()]
        self.assertGreaterEqual(evaluation.summary(results)["intent"], 0.9)
        for lang, score in evaluation.by_language(results).items():
            self.assertGreaterEqual(score, 0.85, lang)
        before = [evaluation.baseline(c, allowed) for c in evaluation.load()]
        self.assertLess(evaluation.summary(before)["intent"], evaluation.summary(results)["intent"])

    def test_normalising(self):
        self.assertEqual(understand.normalise("Wher can I sel my COFEE??"), "where can i sell my coffee")
        self.assertIn("40 kg", understand.normalise("Wandiika kilo 40 eza kasooli"))
        self.assertIn("b emmwanyi", understand.normalise("Abaguzi b'emmwanyi"))
        self.assertEqual(understand.read("abalimi abalima emmwanyi").normal, "abalimi abalima emmwanyi")

    def test_reads_crops_regions_and_numbers(self):
        r = understand.read("Ebbeeyi ya kasooli mu Gulu erinnya?")
        self.assertEqual((r.intent, r.args), ("price_trends", {"crop": "Maize", "region": "northern"}))
        r = understand.read("Record 35 kg of beans from Okello at 4,200")
        self.assertEqual(r.args, {"crop": "Beans", "weight_kg": 35, "price_per_kg": 4200, "farmer": "Okello"})
        self.assertIsNone(understand.read("Tell me a story").intent)
        self.assertEqual(understand.read("How do I record a purchase?").intent, "help")

    def test_only_approved_synonyms_are_used(self):
        cache.clear()
        ViciSynonym.objects.create(phrase="nfuna ssente", intent="payout_summary")
        self.assertIsNone(understand.read("nfuna ssente").intent)
        ViciSynonym.objects.update(status=ViciSynonym.Status.APPROVED)
        cache.clear()
        self.assertEqual(understand.read("nfuna ssente").intent, "payout_summary")
        cache.clear()


class NextStepTests(OrgTestBase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_counts_come_from_the_database_and_respect_roles(self):
        self.assertIsNone(nudges.next_step(self.org, OrgMembership.objects.get(organization=self.org, user=self.owner)))
        cache.clear()
        for kg in (100, 200):
            CollectionRecord.objects.create(organization=self.org, centre=self.centre, outgrower=self.farmer,
                                            recorded_by=self.owner, crop_name="Maize", weight_kg=kg, price_per_kg=1000,
                                            net_payable=kg * 1000)
        step = nudges.next_step(self.org, OrgMembership.objects.get(organization=self.org, user=self.owner))
        self.assertEqual((step["key"], step["params"], step["ask"]), ("vici.next_unpaid", {"count": 2}, "vici.ask_unpaid"))
        self.assertIsNone(nudges.next_step(self.org, OrgMembership.objects.get(organization=self.org, user=self.owner), used=["payout_summary"]))
        viewer, client = self.add_member("viewer")
        self.assertIsNone(nudges.next_step(self.org, OrgMembership.objects.get(organization=self.org, user=viewer)))
        self.assertEqual(client.get(f"/api/v1/vici/org/{self.org.slug}/next/").json(), {"next": None})


@override_settings(ANTHROPIC_API_KEY="test-key", SUNBIRD_API_KEY="", VICI_LOCAL_URL="")
class HarnessAndLearningTests(OrgTestBase):
    def _chat(self, messages, *responses):
        fake = mock.Mock()
        fake.beta.messages.create.side_effect = list(responses)
        with mock.patch("vici.agent._client", return_value=fake):
            r = self.c.post(f"/api/v1/vici/org/{self.org.slug}/chat/", {"messages": messages}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json(), fake

    def test_bad_tool_input_is_never_run(self):
        tools = definitions_for("owner")
        self.assertIsNotNone(invalid_input("prepare_purchase", {"weight_kg": "lots"}, tools))
        self.assertIsNotNone(invalid_input("list_purchases", {"surprise": 1}, tools))
        self.assertIsNotNone(invalid_input("no_such_tool", {}, tools))
        self.assertIsNone(invalid_input("list_purchases", {"days": 7, "payout_status": "pending"}, tools))
        content, is_error, action = use_tool("prepare_purchase", {"farmer": "x", "crop": "maize", "weight_kg": "lots",
                                                                  "price_per_kg": 1}, self.org, "owner")
        self.assertEqual((is_error, action), (True, None))

    def test_cut_off_answer_shows_whole_sentences_and_runs_no_tool(self):
        call = SimpleNamespace(type="tool_use", id="t1", name="workspace_overview", input={})
        text = SimpleNamespace(type="text", text="You have 3 farmers. The biggest unpaid bal")
        body, fake = self._chat([{"role": "user", "content": "How are we doing?"}], _resp("max_tokens", [text, call]))
        self.assertEqual((body["reply"], body["tools_used"]), ("You have 3 farmers.", []))
        sent = fake.beta.messages.create.call_args.kwargs
        self.assertEqual(sent["thinking"], {"type": "adaptive"})
        self.assertIn("Word reader", sent["system"][1]["text"])
        self.assertEqual(sent["system"][0]["cache_control"], {"type": "ephemeral"})

    def test_answer_carries_one_next_step(self):
        cache.clear()
        CollectionRecord.objects.create(organization=self.org, centre=self.centre, outgrower=self.farmer,
                                        recorded_by=self.owner, crop_name="Maize", weight_kg=10, price_per_kg=1000,
                                        net_payable=10000)
        ok = SimpleNamespace(type="text", text="Fine.")
        body, _ = self._chat([{"role": "user", "content": "How many farmers grow maize?"}], _resp("end_turn", [ok]))
        self.assertEqual(body["next"]["key"], "vici.next_unpaid")
        cache.clear()

    def test_asking_again_and_thumbs_down_are_noted(self):
        ok = SimpleNamespace(type="text", text="Sorry.")
        self._chat([{"role": "user", "content": "ssente zaffe ziri wa"},
                    {"role": "assistant", "content": "I don't know."},
                    {"role": "user", "content": "Which farmers have we not paid? Call 0772 123 456"}], _resp("end_turn", [ok]))
        miss = ViciMiss.objects.get(kind=ViciMiss.Kind.REPHRASED)
        self.assertEqual((miss.intent, miss.earlier), ("payout_summary", "ssente zaffe ziri wa"))
        self.assertIn("[phone]", miss.text)
        r = self.c.post(f"/api/v1/vici/org/{self.org.slug}/feedback/",
                        {"question": "where sell", "reply": "No idea.", "lang": "en"}, format="json")
        self.assertEqual(r.status_code, 204)
        self.assertTrue(ViciMiss.objects.filter(kind=ViciMiss.Kind.THUMBS_DOWN).exists())

    def test_improve_proposes_and_queues_for_review_only(self):
        for _ in range(2):
            ViciMiss.objects.create(organization=self.org, kind=ViciMiss.Kind.REPHRASED, text="Which farmers are unpaid?",
                                    earlier="ensimbi zange ziri wa", intent="payout_summary")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "review.json"
            call_command("vici_improve", out=str(out), stdout=StringIO())
            report = json.loads(out.read_text())
        self.assertIn("ensimbi", {p["phrase"] for p in report["proposed_synonyms"]})
        self.assertTrue(report["proposed_eval_cases"])
        self.assertFalse(ViciSynonym.objects.exclude(status=ViciSynonym.Status.PENDING).exists())
        self.assertTrue(ViciSynonym.objects.filter(phrase="ensimbi", intent="payout_summary").exists())

    def test_evaluate_scores_offline_without_network(self):
        out = StringIO()
        with mock.patch("vici.agent._client", side_effect=AssertionError("no API call offline")):
            call_command("vici_evaluate", "--baseline", stdout=out)
        self.assertIn("now (word reader)", out.getvalue())
        with self.assertRaises(CommandError):
            call_command("vici_evaluate", "--live", "--org", self.org.slug, stdout=StringIO())  # no --yes


# ── a record said to Vici: card, one tap, undo (R1–R7 in record_tasks.py) ──────

from datetime import date, timedelta  # noqa: E402

from inventory.models import StockMovement  # noqa: E402
from inventory.services import ledger_stock  # noqa: E402
from listings.models import FarmExpense, FarmIncome, Listing  # noqa: E402

from . import record_parser, record_tasks, spoken_records  # noqa: E402


class LugandaRecordParseTests(SimpleTestCase):
    """Ten things a farmer says in Luganda, read with no model."""

    TODAY = date(2026, 12, 30)
    PRODUCTS = [(1, "Tomatoes", "kg"), (2, "Maize", "kg"), (3, "Beans", "bag"), (4, "Cows", "head"), (6, "Matooke", "bunch")]

    def test_ten_luganda_records(self):
        y = (self.TODAY - timedelta(days=1)).isoformat()
        t = self.TODAY.isoformat()
        for text, kind, quantity, amount, listing, day in [
            ("Leero nkungudde ennyaanya 20", "harvest", 20, None, 1, t),
            ("Jjo nkungudde kasooli kilo ebikumi bibiri", "harvest", 200, None, 2, y),
            ("Nkungudde ebijanjaalo ensawo ttaano", "harvest", 5, None, 3, t),
            ("Ntunze ente bbiri ku bukadde busatu", "sale", 2, 3_000_000, 4, t),
            ("Nsasudde abapakasi emitwalo etaano", "expense", None, 50_000, None, t),
            ("Ngulidde ebigimusa emitwalo kkumi na ttaano jjo", "expense", None, 150_000, None, y),
            ("Ennyaanya kilo kkumi zivunze", "loss", 10, None, 1, t),
            ("Ente emu efudde leero", "loss", 1, None, 4, t),
            ("Twongedde kasooli kilo amakumi ataano mu sitoowa", "stock", 50, None, 2, t),
            ("Leero ntunze matooke enkota amakumi abiri ku mitwalo kkumi na munaana", "sale", 20, 180_000, 6, t),
        ]:
            r = record_parser.task(text, self.TODAY, self.PRODUCTS)
            self.assertIsNotNone(r, text)
            self.assertEqual((r["kind"], r["quantity"], r["amount"], r["listing"], r["date"]),
                             (kind, quantity, amount, listing, day), text)

    def test_r4_r6_no_future_and_no_questions(self):
        r = record_parser.task("Enkya nja kukungula ennyaanya 30", self.TODAY, self.PRODUCTS)
        self.assertTrue(r["future"])
        self.assertIn("date", r["missing"])  # the card cannot be saved until a past day is chosen
        for text in ("Twatunze ssente meka jjo?", "Twatunze ki jjo", "how many tomatoes did we harvest",
                     "Nnaguze kasooli kilo 200 okuva ewa Nambi ku 1200", "Buy 500 kg maize at 1200 by March",
                     "add a farmer Sarah 0772555001"):
            self.assertIsNone(record_parser.task(text, self.TODAY, self.PRODUCTS), text)


@override_settings(ANTHROPIC_API_KEY="test-key", SUNBIRD_API_KEY="", VICI_LOCAL_URL="")
class RecordTaskTests(OrgTestBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        Organization.objects.filter(pk=self.org.pk).update(plan="premium")
        self.org.refresh_from_db()
        self.tomatoes = Listing.objects.create(seller=self.owner, organization=self.org, name="Tomatoes",
                                               category="Vegetables", quantity=120, unit="kg", price=2000,
                                               district="Wakiso")

    def _say(self, text, client=None):
        with mock.patch("vici.agent._client", side_effect=AssertionError("a record needs no model")):
            r = (client or self.c).post(f"/api/v1/vici/org/{self.org.slug}/chat/",
                                        {"messages": [{"role": "user", "content": text}], "lang": "lg"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def _save(self, record, client=None):
        keep = ("kind", "amount", "quantity", "listing", "product", "unit", "category", "date")
        body = {k: v for k, v in record.items() if k in keep and v not in (None, "")}
        return (client or self.c).post("/api/v1/vici/records/save/", {**body, "org": self.org.slug}, format="json")

    def _undo(self, token, client=None):
        return (client or self.c).post("/api/v1/vici/records/undo/", {"undo": token, "org": self.org.slug}, format="json")

    def _writes(self):
        return StockMovement.objects.count(), FarmIncome.objects.count(), FarmExpense.objects.count()

    def test_r1_the_card_writes_nothing_and_one_save_writes_once(self):
        before = self._writes()
        body = self._say("Leero nkungudde ennyaanya 20")
        self.assertEqual(body["code"], "record")
        rec = body["action"]["record"]
        self.assertEqual((rec["kind"], rec["quantity"], rec["listing"], rec["missing"]),
                         ("harvest", 20, self.tomatoes.pk, []))
        action = actions.prepare("prepare_record", {"kind": "harvest", "product": "tomatoes", "quantity": 20},
                                 self.org, "owner")
        self.assertEqual(action["record"]["listing"], self.tomatoes.pk)
        self.assertEqual(self._writes(), before)  # neither the words nor Claude's tool wrote anything
        r = self._save(rec)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["stock"]["stock_left"], ledger_stock(self.tomatoes.pk)), (140, 140))
        self.assertEqual(self._writes(), (before[0] + 1, before[1], before[2]))

    def test_r2_plan_and_role_gate(self):
        viewer, viewer_c = self.add_member("viewer")
        self.assertEqual(self._say("Leero nkungudde ennyaanya 20", viewer_c)["code"], "record_role")
        rec = {"kind": "harvest", "quantity": 20, "listing": self.tomatoes.pk}
        self.assertEqual(self._save(rec, viewer_c).status_code, 403)
        with self.assertRaises(PermissionError):
            actions.prepare("prepare_record", {"kind": "harvest"}, self.org, "viewer")
        _, accountant_c = self.add_member("accountant")
        self.assertEqual(self._save(rec, accountant_c).status_code, 403)  # money role, but no stock role
        self.assertEqual(self._save({"kind": "expense", "amount": 5000}, accountant_c).status_code, 201)
        Organization.objects.filter(pk=self.org.pk).update(plan="starter")
        self.org.refresh_from_db()
        self.assertEqual(self._say("Leero nkungudde ennyaanya 20")["code"], "record_plan")
        self.assertEqual(self._save(rec).status_code, 403)
        with self.assertRaises(actions.NotReady):
            actions.prepare("prepare_record", {"kind": "harvest"}, self.org, "owner")
        self.assertEqual(ledger_stock(self.tomatoes.pk), 120)

    def test_r3_stock_never_goes_below_zero(self):
        self.assertEqual(self._save({"kind": "loss", "quantity": 500, "listing": self.tomatoes.pk}).status_code, 400)
        harvest = self._save({"kind": "harvest", "quantity": 20, "listing": self.tomatoes.pk}).json()
        self.assertEqual(self._save({"kind": "loss", "quantity": 130, "listing": self.tomatoes.pk}).status_code, 201)
        self.assertEqual(self._undo(harvest["undo"]).status_code, 400)  # taking 20 back from 10 would go below zero
        self.assertEqual(ledger_stock(self.tomatoes.pk), 10)

    def test_r4_no_record_in_the_future(self):
        with self.assertRaises(actions.NotReady):
            actions.prepare("prepare_record", {"kind": "harvest", "quantity": 1, "product": "Tomatoes",
                                               "date": "2999-01-01"}, self.org, "owner")
        r = self._save({"kind": "harvest", "quantity": 1, "listing": self.tomatoes.pk, "date": "2999-01-01"})
        self.assertEqual(r.status_code, 400)

    def test_r5_undo_reverses_exactly_once_and_only_by_its_maker(self):
        body = self._say("Ntunze ennyaanya kilo 20 ku mitwalo ena")
        rec = body["action"]["record"]
        self.assertEqual((rec["kind"], rec["quantity"], rec["amount"]), ("sale", 20, 40000))
        saved = self._save(rec).json()
        self.assertEqual((ledger_stock(self.tomatoes.pk), FarmIncome.objects.count()), (100, 1))
        _, manager_c = self.add_member("manager")
        self.assertEqual(self._undo(saved["undo"], manager_c).status_code, 403)
        r = self._undo(saved["undo"])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((ledger_stock(self.tomatoes.pk), FarmIncome.objects.count()), (120, 0))
        back = StockMovement.objects.filter(listing=self.tomatoes).order_by("-id").first()
        self.assertEqual((back.direction, back.reason, back.quantity), ("in", "adjustment", 20))
        self.assertEqual(self._undo(saved["undo"]).status_code, 400)  # only once
        self.assertEqual(ledger_stock(self.tomatoes.pk), 120)
        late = self._save({"kind": "expense", "amount": 5000}).json()
        with mock.patch("vici.spoken_records.UNDO_SECONDS", -1):
            self.assertEqual(self._undo(late["undo"]).status_code, 400)
        self.assertEqual(FarmExpense.objects.count(), 1)

    def test_r6_questions_go_to_the_model(self):
        for text in ("Twatunze ennyaanya mmeka jjo?", "How much did we sell this week",
                     "Record 35 kg of beans from Okello at 4,200"):
            self.assertIsNone(record_tasks.from_chat([{"role": "user", "content": text}], self.org,
                                                     OrgMembership.objects.get(user=self.owner), self.owner), text)

    def test_r7_next_step_counts_buyers_for_that_crop(self):
        from trade.models import BuyerRequest

        buyer = make_user("Buyer", role="buyer")
        BuyerRequest.objects.create(buyer=buyer, product_name="Tomatoes", category="Vegetables", quantity=500, unit="kg",
                                    district="Kampala", deadline=date.today() + timedelta(days=7))
        r = self._save({"kind": "harvest", "quantity": 20, "listing": self.tomatoes.pk}).json()
        self.assertEqual(r["next"]["key"], "vici.next_buyers")
        self.assertEqual((r["next"]["params"]["count"], r["next"]["params"]["crop"]), (1, "Tomatoes"))
