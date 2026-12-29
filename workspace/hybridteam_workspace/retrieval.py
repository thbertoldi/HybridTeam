"""Project-scoped search contract shared by the Studio, the controller and the search service.

Keep this module independent of the web framework, database and embedding runtime.
Only the project authority can decide whether a revision is visible or usable.
"""

import http.client
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

VERSION = "retrieval-v1"
ENV = "HYBRIDTEAM_RETRIEVAL_"
MAX_BYTES = 16 * 1024 * 1024
FIELDS = {"digest": 64, "title": 512, "applies": 4096, "exception": 4096}
HEX = re.compile(r"[a-f0-9]{64}")
PROJECT = re.compile(r"[\w./:-]{1,256}", re.ASCII)
FILE = re.compile(r"(?<![\w.-])[\w-]+\.[a-z][a-z0-9]{0,9}(?![\w-])")
NEGATED = re.compile(
    r"\b(?:avoid|exclude|except|ignore|never|not|skip|without|cannot|don['’]t|"
    r"nao|nunca|sem|exceto|evit[ae]r?|exclu[ai]r?|ignor[ae]r?)\b"
)
COMMON_WORDS = """
    about add after again against also and any are before being between both can change check code
    confirm could create data deliver does each edit ensure example existing file find first fix for
    from function have help how hybridteam implement include into issue just keep make need new one
    only original our please project regression report review run should show studio support task
    test that the then these this through update use user using validate verify want what when where
    which will with would write your
    ajustar alterar alguma algum antes arquivo atualizar ate codigo com como confirme criar dado dessa
    desse deve dos das editar essa esse esta este exemplo fazer favor funcao gostaria implementar mais
    mostrar mudar nossa nosso nova novo onde para pela pelo por precisa preciso projeto qual quando que
    quero relatorio revisar sobre sua tarefa testar teste uma usar validar verificar
"""
COMMON = frozenset(COMMON_WORDS.split())
# Small, explicit vocabulary for lexical evidence and exclusions. Preserve the
# reviewed wording in the response. A translation never supplies a new instruction.
ALIASES = {
    alias: group[0]
    for group in (
        ("cost", "price", "pricing", "billing", "preco", "precificacao", "cobranca", "custo", "faturamento"),
        ("invoice", "fatura"), ("mobile", "movei", "movel", "celular"), ("device", "dispositivo"),
        ("verdict", "parecer", "veredito"), ("usage", "consumo", "uso"), ("receipt", "recibo"),
        ("metric", "metrica"), ("migration", "migracao"), ("guide", "guia"), ("command", "comando"),
        ("request", "requisicao"), ("response", "resposta"), ("parameter", "parametro"),
        ("variable", "variavel", "variavei"), ("environment", "ambiente"),
        ("deployment", "deploy", "implantacao"), ("integration", "integracao"),
        ("approval", "aprovacao"), ("permission", "permissao", "permissoe"),
        ("agent", "agente"), ("model", "modelo"), ("requested", "solicitado", "solicitada"),
        ("provider", "provedor"), ("routing", "roteamento"), ("evidence", "evidencia"),
        ("document", "documento"), ("delivery", "entrega"), ("knowledge", "conhecimento"),
        ("execution", "execucao"), ("search", "busca", "pesquisa"), ("bilingual", "bilingue"),
        ("notification", "notificacao", "notificacoe"), ("dashboard", "painel"),
    )
    for alias in group
}


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def terms(text):
    result = {}
    for word in re.findall(r"[^\W_]+", text.casefold()):
        key = normalize(word)
        if len(key) < 3 or key.isdigit():
            continue
        if len(key) > 3 and key.endswith("s") and not key.endswith(("ss", "us", "is")):
            key = key[:-1]
        if key not in COMMON:
            result[ALIASES.get(key, key)] = word
    for phrase, key in ((r"\bbancos? de dados\b", "database"), (r"\btempo[- ]limite\b", "timeout")):
        if match := re.search(phrase, text.casefold()):
            result[key] = match[0]
    return result


@dataclass(frozen=True)
class Candidate:
    doc: dict
    terms: list[str]
    exact_file: bool

    @property
    def lexical(self):
        return self.exact_file or len(self.terms) >= 2

    @property
    def passage(self):
        return self.doc["title"] + " " + self.doc["applies"]


def candidates(query, documents, limit):
    """Veto before either ranking method. Never fetch documents from a result ID."""
    if (type(limit) is not int or not 1 <= limit <= 20 or not isinstance(query, str)
            or not query.strip() or len(query) > 8000 or not isinstance(documents, list)):
        raise ValueError("Invalid search inputs.")
    requested = set(terms(query))
    files = set(FILE.findall(query.casefold()))
    if NEGATED.search(normalize(query)):
        return {}, "negated"
    if not files and len(requested) < 2:
        return {}, "insufficient_context"
    seen, eligible = set(), {}
    for doc in documents:
        if (not isinstance(doc, dict) or doc.keys() != FIELDS.keys()
                or any(not isinstance(doc[k], str) or len(doc[k]) > size for k, size in FIELDS.items())
                or not HEX.fullmatch(doc["digest"]) or doc["digest"] in seen
                or not doc["title"].strip() or not doc["applies"].strip()):
            raise ValueError("Invalid searchable revision.")
        seen.add(doc["digest"])
        scope = doc["title"] + " " + doc["applies"]
        topics = terms(scope)
        scoped_files = set(FILE.findall(scope.casefold()))
        paths = sorted(files & scoped_files)
        if files and scoped_files and not paths:
            continue
        shared = sorted(requested.intersection(topics))
        vetoes = terms(doc["exception"])
        if (requested & (vetoes.keys() - topics.keys()) or (vetoes and vetoes.keys() <= requested)
                or files.intersection(FILE.findall(doc["exception"].casefold()))):
            if paths or len(shared) >= 2:
                # Dropping a directly matching, excluded subject must not promote a weak neighbor.
                return {}, "scope_conflict"
            continue
        eligible[doc["digest"]] = Candidate(doc, paths or [topics[t] for t in shared[:4]], bool(paths))
    return eligible, None if eligible else "no_eligible_matches"


def result(reason=None, *, degraded=False, model=None, revision=None):
    return {"version": VERSION, "mode": "hybrid" if model else "lexical", "model": model,
            "modelRevision": revision, "degraded": degraded, "reason": reason, "matches": []}


def rank(eligible, limit, *, scores=None, threshold=None, model=None, revision=None, fallback=None):
    """Prefer explicit file and term evidence. Use vectors to order ties and fill an empty shortlist."""
    reply = result(fallback, degraded=bool(fallback), model=model, revision=revision)
    matches = []
    lexical = any(c.lexical for c in eligible.values())
    for digest, c in eligible.items():
        score = scores[digest] if scores is not None else None
        semantic = score is not None and score >= threshold
        if not c.lexical and (lexical or not semantic):
            continue
        method = ("hybrid" if semantic else "lexical") if c.lexical else "semantic"
        order = (not c.exact_file, -len(c.terms) if lexical else 0, -score if score is not None else 0,
                 c.doc["title"].casefold(), digest)
        matches.append((order, {"digest": digest, "terms": c.terms, "method": method, "semanticScore": score}))
    matches.sort(key=lambda item: item[0])
    if not matches:
        reply["reason"] = fallback or "no_match"
        return reply
    if not lexical and len(matches) > 1 and matches[1][0][2] - matches[0][0][2] <= 0.01:
        reply["reason"] = "ambiguous"
        return reply
    # Different revisions with indistinguishable public scopes could conflict.
    scopes = [normalize(eligible[m["digest"]].passage).strip() for _, m in matches]
    if any(scopes.count(scope) > 1 for scope in scopes[:limit]):
        reply["reason"] = "ambiguous"
        return reply
    for position, (_, match) in enumerate(matches[:limit if lexical else 1], 1):
        if (position > 1 and model and not eligible[match["digest"]].exact_file
                and match["semanticScore"] < threshold):
            continue
        reply["matches"].append({**match, "rank": len(reply["matches"]) + 1})
    return reply


class Rejected(ValueError):
    """An authentication or contract error must not become an availability fallback."""


def cutoff(model):
    default = "0.84701342" if model == "intfloat/multilingual-e5-small" else "0.625"
    value = float(os.getenv(ENV + "MIN_SCORE", default))
    if not 0 < value <= 1:
        raise Rejected("Invalid similarity cutoff.")
    return value


def post(url, token, payload, timeout, max_response):
    """Direct, bounded JSON call. No redirects, proxy discovery, cookies or credentials in the URL."""
    target = urlsplit(url)
    host = target.hostname or ""
    local = host in {"127.0.0.1", "localhost", "::1"} or host.endswith((".svc", ".svc.cluster.local"))
    if (not local or target.username is not None or target.password is not None or target.query
            or target.fragment or target.scheme not in ("http", "https")
            or not 0 < timeout <= 120):
        raise Rejected("Invalid internal endpoint.")
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    if len(body) > MAX_BYTES:
        raise Rejected("Search request exceeds its size limit.")
    connection = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
    client = connection(host, target.port, timeout=timeout)
    try:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        client.request("POST", target.path, body, headers)
        response = client.getresponse()
        if response.status >= 500 or response.status == 429:
            raise OSError("Search service unavailable.")
        if response.status != 200:
            raise Rejected("Request rejected.")
        data = response.read(max_response + 1)
        if len(data) > max_response:
            raise Rejected("Unexpected response size.")
        return json.loads(data)
    finally:
        client.close()


def exploration_cutoff(model, threshold):
    # Only a deliberate search for related work may trade precision for coverage.
    # Never override an operator-specified threshold or extrapolate to another encoder.
    if model == "BAAI/bge-m3" and ENV + "MIN_SCORE" not in os.environ:
        return min(threshold, 0.525)
    return threshold


def checked(reply, eligible, limit, *, explore=False):
    """A service cannot add revisions or quote material outside the authorized projection."""
    matches = reply["matches"]
    if (reply.keys() != result().keys() or reply["version"] != VERSION
            or not isinstance(matches, list) or len(matches) > limit or type(reply["degraded"]) is not bool
            or reply["reason"] not in (None, "no_match", "ambiguous", "model_unavailable")
            or (reply["reason"] in ("ambiguous", "no_match") and matches)):
        raise Rejected("Unexpected search reply.")
    hybrid = reply["mode"] == "hybrid"
    if hybrid:
        if (reply["degraded"] or reply["reason"] == "model_unavailable"
                or reply["model"] != os.getenv(ENV + "MODEL", reply["model"])
                or reply["modelRevision"] != os.getenv(ENV + "MODEL_REVISION", reply["modelRevision"])
                or not all(re.fullmatch(r"[\w.:-][\w./:-]{0,159}", reply[key], re.ASCII)
                           for key in ("model", "modelRevision"))):
            raise Rejected("Invalid model identity.")
    elif (reply["mode"] != "lexical" or not reply["degraded"] or reply["model"] is not None
          or reply["modelRevision"] is not None or reply["reason"] not in ("model_unavailable", "ambiguous")):
        raise Rejected("Invalid fallback mode.")
    seen = set()
    lexical = any(c.lexical for c in eligible.values())
    minimum = cutoff(reply["model"]) if hybrid else None
    if hybrid and explore:
        minimum = exploration_cutoff(reply["model"], minimum)
    for position, item in enumerate(matches, 1):
        digest, score = item["digest"], item["semanticScore"]
        if (item.keys() != {"digest", "terms", "rank", "method", "semanticScore"}
                or digest not in eligible or digest in seen or type(item["rank"]) is not int or item["rank"] != position
                or item["terms"] != eligible[digest].terms
                or eligible[digest].lexical != lexical or (not lexical and len(matches) != 1)
                or item["method"] not in (("lexical", "hybrid") if eligible[digest].lexical else ("semantic",))
                or (hybrid and (type(score) not in (float, int) or not -1 <= score <= 1))
                or (not hybrid and (item["method"] != "lexical" or score is not None))):
            raise Rejected("Invalid candidate.")
        if hybrid:
            supported = score >= minimum
            if (supported != (item["method"] in ("semantic", "hybrid"))
                    or (position > 1 and not eligible[digest].exact_file and not supported)):
                raise Rejected("The score does not justify the reported match.")
        seen.add(digest)
    return reply


def search(query, documents, *, limit=2, project=None, explore=False):
    """Search an authorized snapshot and return evidence only. No implicit selection or mutation."""
    eligible, reason = candidates(query, documents, limit)
    if reason:
        return result(reason)
    configured = os.environ.get(ENV + "PROJECT")
    endpoint = os.environ.get(ENV + "URL")
    token = os.environ.get(ENV + "TOKEN")
    if not endpoint and not token and not configured:
        return rank(eligible, limit, fallback="not_configured")
    if (not endpoint or not token or not configured or not PROJECT.fullmatch(configured)
            or (project is not None and project != configured)):
        return result("configuration_mismatch", degraded=True)
    request = {"project": configured, "query": query, "documents": [c.doc for c in eligible.values()],
               "limit": limit}
    if explore:
        request["purpose"] = "explore"
    try:
        timeout = float(os.environ.get(ENV + "TIMEOUT", "5"))
        response = post(endpoint.rstrip("/") + "/v1/search", token, request, timeout, 64 * 1024)
        return checked(response, eligible, limit, explore=explore)
    except (OSError, http.client.HTTPException):
        return rank(eligible, limit, fallback="service_unavailable")
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return result("invalid_response", degraded=True)
