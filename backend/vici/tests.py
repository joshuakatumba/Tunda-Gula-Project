from types import SimpleNamespace
from unittest import mock

from django.test import override_settings

from organizations.models import CollectionRecord, OrgMembership
from organizations.tests import OrgTestBase, client_for, make_user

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
