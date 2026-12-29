"""Project retrieval contracts. No network, generated suggestions or live model are required."""

import json
import os
import unittest
from unittest.mock import patch

import test_studio_dispatch as studio
from fastapi.testclient import TestClient
from hybridteam_workspace import retrieval, retrieval_encoder
from hybridteam_workspace.retrieval_service import ProjectIndex, create_app

TOKEN = "test-only-search-secret-" + "x" * 32
PROJECT = studio.REPO
SETTINGS = {"HYBRIDTEAM_RETRIEVAL_PROJECT": PROJECT, "HYBRIDTEAM_RETRIEVAL_TOKEN": TOKEN,
            "HYBRIDTEAM_RETRIEVAL_URL": "http://127.0.0.1:8080"}
QUERY = "Comparar resultados da entrega por avaliação humana"
USAGE = {"digest": "a" * 64, "title": "Usage reconciliation", "applies": "Reported tokens by verdict.",
         "exception": "Pricing and invoices."}
MOBILE = {"digest": "b" * 64, "title": "Dashboard updates", "applies": "Choose polling or push notifications.",
          "exception": "Mobile devices."}


class Encoder:
    """Deterministic vectors that can deliberately favor a forbidden document."""

    name = "tests/embedding"
    revision = "v1"
    dimensions = 2

    def __init__(self):
        self.calls = []
        self.vector = [1.0, 0.0]

    def encode(self, texts, *, query):
        self.calls.append((query, texts))
        if query:
            return [self.vector]
        return [[0.0, 2.0] if text.startswith("Dashboard") else [3.0, 0.0] for text in texts]


class RetrievalTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, SETTINGS))
        for suffix in ("MODEL", "MODEL_REVISION", "MIN_SCORE", "TIMEOUT"):
            os.environ.pop(retrieval.ENV + suffix, None)
        self.encoder = Encoder()
        self.api = self.enterContext(TestClient(create_app(self.encoder)))
        self.headers = {"Authorization": "Bearer " + TOKEN}

    def payload(self, query=QUERY):
        return {"project": PROJECT, "query": query, "limit": 2, "documents": [USAGE, MOBILE]}

    def service(self, url, token, payload, timeout, size):
        self.assertEqual(url, SETTINGS["HYBRIDTEAM_RETRIEVAL_URL"] + "/v1/search")
        self.assertEqual(token, TOKEN)
        response = self.api.post("/v1/search", json=payload, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_service_authorizes_before_inference_and_never_echoes_input(self):
        self.assertEqual(self.api.get("/healthz").json(), {"status": "ok"})
        payload = self.payload("private-query")
        for status, headers, data in (
            (401, {}, payload),
            (401, {"Authorization": "Bearer other"}, payload),
            (403, self.headers, dict(payload, project="other")),
            (422, self.headers, dict(payload, limit=True)),
            (422, self.headers, dict(payload, documents=[dict(USAGE, body="private-body")])),
            (422, self.headers, dict(payload, documents=[USAGE, USAGE])),
        ):
            with self.subTest(status=status, data=data):
                response = self.api.post("/v1/search", headers=headers, json=data)
                self.assertEqual(response.status_code, status)
                self.assertNotIn("private", response.text)
        self.assertEqual(self.encoder.calls, [])

    def test_empty_lexical_result_admits_one_semantic_suggestion_with_revision(self):
        with patch.object(retrieval, "post", side_effect=self.service):
            result = retrieval.search(QUERY, [USAGE, MOBILE], project=PROJECT)
        self.assertFalse(result["degraded"])
        self.assertEqual((result["version"], result["model"], result["modelRevision"]),
                         ("retrieval-v1", self.encoder.name, self.encoder.revision))
        self.assertEqual(result["matches"], [{"digest": USAGE["digest"], "terms": [], "method": "semantic",
                                               "rank": 1, "semanticScore": 1.0}])

    def test_explicit_file_and_bilingual_terms_outweigh_unrelated_cosine(self):
        self.encoder.vector = [0.0, 1.0]
        with patch.object(retrieval, "post", side_effect=self.service):
            for query in ("Comparar consumo de tokens por parecer.", "Compare usage of tokens by verdict."):
                result = retrieval.search(query, [USAGE, MOBILE])
                self.assertEqual(len(result["matches"]), 1)
                first = result["matches"][0]
                self.assertEqual((first["digest"], first["terms"], first["method"]),
                                 (USAGE["digest"], ["tokens", "usage", "verdict"], "lexical"))
            doc = dict(USAGE, title="Packaging for retry.py")
            result = retrieval.search("Edit retry.py", [doc, dict(MOBILE, title="Dashboard for other.py")])
            self.assertEqual([m["terms"] for m in result["matches"]], [["retry.py"]])

    def test_bilingual_exceptions_negation_and_specific_file_conflicts_precede_any_call(self):
        with patch.object(retrieval, "post") as backend:
            for text, doc in (
                ("Mostrar preço de tokens por parecer", USAGE),
                ("Compare prices of token usage by verdict", USAGE),
                ("Use polling no painel em dispositivos móveis", MOBILE),
                ("Do not summarize token usage by verdict", USAGE),
                ("Não resumir o consumo por parecer", USAGE),
                ("Billing for tokens", dict(USAGE, title="Token pricing", exception="Pricing.")),
                ("Inspect other.py", dict(USAGE, title="Fix usage.py")),
            ):
                with self.subTest(text=text):
                    self.assertFalse(retrieval.search(text, [doc])["matches"])
            backend.assert_not_called()

    def test_full_document_query_keeps_the_last_subject_and_veto(self):
        with patch.object(retrieval, "post", side_effect=self.service) as backend:
            full = "Token usage by verdict".rjust(8000, " ")
            self.assertEqual(retrieval.search(full, [USAGE])["matches"][0]["digest"], USAGE["digest"])
            self.assertEqual(self.encoder.calls[0], (True, [full]))
            with self.assertRaises(ValueError):
                retrieval.search(full + "!", [USAGE])
            conflict = ("Token usage by verdict" + " " * 7970 + " pricing")
            self.assertEqual(len(conflict), 8000)
            reply = retrieval.search(conflict, [USAGE, MOBILE])
            self.assertEqual((reply["reason"], reply["matches"]), ("scope_conflict", []))
            self.assertEqual(backend.call_count, 1)

    def test_secondary_lexical_overlap_needs_independent_support(self):
        second = dict(MOBILE, applies="Report token usage in the dashboard.")
        result = ProjectIndex(self.encoder, 0.625).search("Reporting token usage by verdict", [USAGE, second], 2)
        self.assertEqual([m["digest"] for m in result["matches"]], [USAGE["digest"]])

    def test_cached_vectors_are_allowed_only_for_the_current_digest_and_passage(self):
        index = ProjectIndex(self.encoder, 0.8)
        self.assertEqual(index.search(QUERY, [USAGE], 2)["matches"][0]["digest"], USAGE["digest"])
        self.assertEqual(len(self.encoder.calls), 2)
        self.assertTrue(index.search(QUERY, [USAGE], 2)["matches"])
        self.assertEqual(len(self.encoder.calls), 3)
        self.assertFalse(index.search(QUERY, [], 2)["matches"])
        self.assertFalse(index.search(QUERY, [dict(USAGE, title="Dashboard")], 2)["matches"])
        self.assertEqual(len(self.encoder.calls), 5)
        self.assertNotIn(QUERY, repr(index.vectors))
        self.assertNotIn(USAGE["applies"], repr(index.vectors))

    def test_conflicting_scopes_and_close_semantic_scores_abstain(self):
        index = ProjectIndex(self.encoder, 0.8)
        for query, second in (
            ("Token usage by verdict", dict(USAGE, digest="c"*64)),
            (QUERY, dict(USAGE, digest="c"*64, title="Comparable alternative")),
        ):
            response = index.search(query, [USAGE, second], 1)
            self.assertEqual((response["reason"], response["matches"]), ("ambiguous", []))

    def test_invalid_vectors_cannot_create_semantic_evidence(self):
        for vector in ([1], [0, 0], [True, False], [float("nan"), 0], [float("inf"), 1]):
            self.encoder.vector = vector
            with patch.object(retrieval, "post", side_effect=self.service):
                reply = retrieval.search("Token usage by verdict", [USAGE])
                self.assertTrue(reply["degraded"])
                self.assertEqual((reply["mode"], reply["reason"]), ("lexical", "model_unavailable"))
                self.assertIsNone(reply["matches"][0]["semanticScore"])
                self.assertFalse(retrieval.search(QUERY, [USAGE])["matches"])

    def test_only_unavailability_admits_a_local_fallback(self):
        query = "Token usage by verdict"
        with patch.object(retrieval, "post", side_effect=TimeoutError()):
            reply = retrieval.search(query, [USAGE])
            self.assertTrue(reply["degraded"])
            self.assertEqual(reply["matches"][0]["method"], "lexical")
            self.assertEqual(reply["reason"], "service_unavailable")
        with patch.object(retrieval, "post", side_effect=retrieval.Rejected()) as backend:
            self.assertFalse(retrieval.search(query, [USAGE], project="other")["matches"])
            backend.assert_not_called()
            self.assertFalse(retrieval.search(query, [USAGE])["matches"])
        with patch("http.client.HTTPConnection.request") as network:
            for url in ("http://external.invalid", "https://external.invalid", "http://user@localhost"):
                with self.assertRaises(retrieval.Rejected):
                    retrieval.post(url, TOKEN, {}, 5, 1000)
            network.assert_not_called()

    def test_service_cannot_supply_an_unauthorized_digest_or_unreviewed_evidence(self):
        original = ProjectIndex(self.encoder, 0.8).search(QUERY, [USAGE], 2)
        for alteration in ({"digest": MOBILE["digest"]}, {"terms": ["private"]}, {"source": "forged"},
                           {"rank": 2}, {"semanticScore": 1.2}, {"semanticScore": -0.99},
                           {"semanticScore": 0.62}, {"method": "lexical"}):
            modified = dict(original, matches=[{**original["matches"][0], **alteration}])
            with patch.object(retrieval, "post", return_value=modified):
                result = retrieval.search(QUERY, [USAGE])
                self.assertEqual((result["reason"], result["matches"]), ("invalid_response", []))
        with patch.dict(os.environ, {"HYBRIDTEAM_RETRIEVAL_MODEL_REVISION": "v2"}), \
                patch.object(retrieval, "post", return_value=original):
            self.assertFalse(retrieval.search(QUERY, [USAGE])["matches"])

    def test_bge_endpoint_preserves_batch_order_and_rejects_missing_vectors(self):
        endpoint = retrieval_encoder.EmbeddingEndpoint(
            "http://embedding.project.svc/v1/embeddings", "server-secret", "BAAI/bge-m3", "v1"
        )
        records = [{"index": 1, "embedding": [2]}, {"index": 0, "embedding": [3]}]
        response = {"model": endpoint.name, "data": records}
        with patch.object(retrieval_encoder, "post", return_value=response) as call:
            self.assertEqual(endpoint.encode(["one", "two"], query=False), [[3], [2]])
            self.assertEqual(call.call_args.args[2], {"input": ["one", "two"], "model": "BAAI/bge-m3",
                                                      "encoding_format": "float"})
            for invalid in (dict(response, data=records[:1]), dict(response, data=records[:1] * 2),
                            dict(response, model="other")):
                call.return_value = invalid
                with self.assertRaises(ValueError):
                    endpoint.encode(["one", "two"], query=False)

    def test_real_studio_route_reviews_projects_and_rechecks_withdrawal_after_search(self):
        fixture = studio.StudioDispatch()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        with fixture.studio(enabled=False):
            document = {"kind": "Knowledge", "name": "usage", "version": "1.0.0",
                        **{k: USAGE[k] for k in ("title", "applies", "exception")},
                        "source": "Reviewed run 5", "body": "Private instructions for the selected revision."}
            first = fixture.post("memory/save", document=document)
            with patch.object(retrieval, "post") as backend:
                reply = fixture.post("memory/suggest", text=QUERY, explain=True)
                self.assertFalse(reply["suggestions"])
                backend.assert_not_called()
            fixture.decide(first)
            with patch.object(retrieval, "post", side_effect=self.service) as backend:
                reply = fixture.post("memory/suggest", text=QUERY, explain=True)
                self.assertNotIn("Private", json.dumps(backend.call_args.args[2]))
                self.assertNotIn("Reviewed run 5", json.dumps(backend.call_args.args[2]))
                self.assertEqual(reply["suggestions"][0]["match"]["citation"], "Reviewed run 5")
                self.assertEqual(reply["references"][0]["digest"], first["digest"])
                self.assertEqual(reply["retrieval"]["mode"], "hybrid")
                self.assertEqual(fixture.get("tasks"), [])
                fixture.execute.assert_not_called()

            def withdraw(*args):
                result = self.service(*args)
                fixture.decide(first, "withdraw")
                return result

            with patch.object(retrieval, "post", side_effect=withdraw):
                after = fixture.post("memory/suggest", text=QUERY, explain=True, selected=first["digest"])
            self.assertEqual(after["retrieval"]["reason"], "source_changed")
            self.assertEqual((after["references"], after["suggestions"]), ([], []))
            self.assertNotIn(first["digest"], json.dumps(after))


if __name__ == "__main__":
    unittest.main()
