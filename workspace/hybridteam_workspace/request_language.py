"""Select wording for the pilot's fixed questions without sending user data to a model."""

import re

_PORTUGUESE = frozenset({
    "adicionar", "ajustar", "altere", "analisar", "ao", "aos", "apresente", "avaliar", "busca", "com",
    "como", "comparar", "corrigir", "corrija", "criar", "crie", "código", "da", "das", "de", "desenhar",
    "diferenciar", "do", "documento", "dos", "e", "em", "esclarecer", "escreva", "essa", "esse", "está",
    "eu", "evidência", "evidências", "executar", "exibir", "falha", "favor", "faça", "gerar", "gere",
    "guia", "identificar", "implemente", "incluir", "melhorar", "meu", "minha", "mostrar", "na", "nas",
    "no", "nos", "o", "os", "ou", "para", "pela", "pelo", "por", "preciso", "que", "quero", "redija",
    "relatorio", "relatório", "requisito", "revisar", "se", "seja", "sem", "tarefa", "teste", "testes",
    "um", "uma", "usar", "validar", "ver",
})
_ENGLISH = frozenset({
    "add", "an", "and", "as", "at", "build", "by", "check", "compare", "create", "describe", "document",
    "documents", "explain", "fix", "for", "from", "generate", "how", "i", "implement", "improve", "in",
    "is", "it", "make", "my", "need", "of", "on", "or", "please", "read", "report", "review", "revise",
    "show", "test", "tests", "that", "the", "this", "to", "update", "use", "want", "with", "without",
    "write",
})


def portuguese(request):
    # Prefer the owner's instruction over pasted material and quoted code.
    words = re.findall(r"[^\W\d_]+", request.casefold().split("```", 1)[0])[:60]
    score = sum((w in _PORTUGUESE) - (w in _ENGLISH) for w in words)
    return score > 0 or (score == 0 and any(re.search("[ãõçêáíóú]", w) for w in words))
