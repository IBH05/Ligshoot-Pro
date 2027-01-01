"""Términos de informática que los traductores del equipo toman al pie de la letra.

«Push your changes» no es «presiona tus cambios», pero «push the button» sí es
«presiona el botón»: cada regla reconoce la expresión solo en su contexto. A la
traducción avanzada se le dice qué significa; a la rápida, que no admite
indicaciones, se le da la misma frase en inglés corriente.

Se comprueba con `tools/vocabulario_bench.py`.
"""

import re
from typing import NamedTuple

enabled = True          # el banco lo apaga para comparar


class Rule(NamedTuple):
    pattern: re.Pattern
    term: str = ""          # para la avanzada: `term` se traduce `meaning`
    meaning: str = ""
    plain: str = ""         # para la rápida: lo que se pone en su lugar
    fixes: tuple = ()       # para la rápida: (lo que sale, lo correcto)
    when: re.Pattern = None     # además, en alguna parte del texto


def _rule(pattern, *details, when=None, **more):
    return Rule(re.compile(pattern, re.IGNORECASE), *details, **more,
                when=when and re.compile(when, re.IGNORECASE))


_PUSHED = (r"(?= (?:(?:your|my|our|his|her|their|the|these|those|all|any|some|last|latest|local|new) )*"
           r"(?:changes|commits?|code|branch|fix(?:es)?|tags?)\b"
           r"| to (?:the )?(?:main|master|origin|production|prod|remote|github|repo|repository)\b(?! \w*(?:door|road|street)))")
_COMMITS = (("compromisos", "commits"), ("compromiso", "commit"))
_SOFTWARE = (r"\b(?:apps?|applications?|programs?|games?|browser|startup|launch|window|system|server|computer|"
             r"bugs?|fix(?:es|ed)?|release|version|update|driver|install|download|upgrade|deploy|roll(?:ed)? back|"
             r"changelog|code|branch|tests?)\b")
_RULES = {"es": (
    _rule(r"\bpush" + _PUSHED, "push", "subir cambios", "upload"),
    _rule(r"\bpushed" + _PUSHED, "push", "subir cambios", "uploaded"),
    _rule(r"\bpushing" + _PUSHED, "push", "subir cambios", "uploading"),
    _rule(r"\bcommit(?= (?:again|now|first)\b(?! to))", "commit", "hacer commit", "make a commit", _COMMITS),
    _rule(r"\bcommit(?= (?:(?:your|my|our|the|these|those|all|any) )+(?:\w+ )?(?:changes|files?|code|fix(?:es)?|work)\b)",
          "commit", "hacer commit", "make a commit of", _COMMITS),
    _rule(r"\b(?:last|latest|previous|this|that|first|next|new|initial|bad|each|every|git|\d+) commits?\b"
          r"|\bcommits? (?:message|history|hash|log|id|ahead|behind)\b", "commit", "commit", fixes=_COMMITS),
    _rule(r"\bmerge conflict\b", plain="conflict in the merge"),
    _rule(r"\bmerge conflicts\b", plain="conflicts in the merge"),
    _rule(r"\bpull requests?\b", "pull request", "pull request", fixes=tuple(
        (f"{many} de {wrong}", right) for wrong in ("retiro", "retirada", "extracción")
        for many, right in (("solicitudes", "pull requests"), ("solicitud", "pull request")))),
    _rule(r"\bfork(?= (?:this|the|our|my) (?:\w+ )?(?:repo|repository|project)\b)", "fork", "hacer un fork de"),
    _rule(r"\bstar(?= (?:this|the|our|my) (?:\w+ )?(?:repo|repository|project)\b)",
          "star", "dar una estrella a", "give a star to"),
    _rule(r"\bcheck ?out(?= (?:(?:the|a|your|another) )?[\w/.-]+ branch\b)", "checkout", "cambiar a", "switch to"),
    _rule(r"(?<=\bthe )build\b(?! quality|-up| up\b)|(?<=\b(?:this|next|last) )build\b"
          r"|(?<=\b(?:failed|broken|latest) )build\b|(?<=\bnightly )build\b"
          r"|\bbuild(?= (?:failed|failure|passed|succeeded|errors?|number|server|logs?|script|process|status)\b)",
          "build", "compilación", "compilation"),
    _rule(r"(?<=\b(?:this|next) )release\b(?! date)|(?<=\bstable )release\b|(?<=\bprevious )release\b",
          "release", "versión", "version"),
    _rule(r"(?<=\b(?:last) )release\b(?! date)|(?<=\b(?:latest) )release\b(?! date)|(?<=\bnew )release\b(?! date)",
          "release", "versión", "version", when=_SOFTWARE.replace("release|", "")),
    _rule(r"\broll back(?= to\b)", "roll back", "volver", "go back"),
    _rule(r"\broll back\b(?! to\b)", "roll back", "revertir", "undo"),
    _rule(r"\broll(?:ed|ing) back\b", "roll back", "revertir"),
    _rule(r"\bcrash(?:es|ed|ing)? (?:on|at|when|while|during) \w+", "crash", "cierre inesperado", when=_SOFTWARE),
    _rule(r"\bkill(?= (?:(?:the|this|that|all|a) )?(?:\w+ )?(?:process(?:es)?|tasks?|jobs?)\b)",
          "kill", "finalizar", "end"),
    _rule(r"(?<!ran )(?<!run )(?<!running )\bout of memory\b", "out of memory", "memoria insuficiente",
          "insufficient memory"),
    _rule(r"\bscripts?\b", "script", "script", fixes=(
        ("guiones", "scripts"), ("guión", "script"), ("guion", "script")),
          when=r"\b(?:runs?|running|execut\w+|files?|install\w*|shell|python|bash|powershell|commands?|servers?|"
               r"code|deploy|builds?|errors?|failed)\b"),
    _rule(r"\byou(?:['’]| a)re muted\b", "muted", "silenciado", "you are silenced"),
    _rule(r"\bin thread\b", "thread", "hilo", "in the thread"),
    _rule(r"\bthread\b.*\b(?:reply|replies|post|comments?)\b", "thread", "hilo"),
    _rule(r"\bout of stock\b", "out of stock", "agotado"),
    _rule(r"\bsign(?:ed)? in\b|\blog(?:ged)? in\b", "sign in", "iniciar sesión"),
)}


def _rules(text, target):
    return [rule for rule in _RULES.get(target, ()) if enabled
            and rule.pattern.search(text) and (not rule.when or rule.when.search(text))]


def hints(text, target):
    """[(término, traducción)] de lo que aparece en el texto."""
    return list(dict.fromkeys((rule.term, rule.meaning) for rule in _rules(text, target) if rule.term))


def simplify(text, target):
    """El mismo texto sin la jerga que la traducción rápida no entiende."""
    for rule in _rules(text, target):
        if rule.plain:
            text = rule.pattern.sub(
                lambda match, plain=rule.plain:
                plain[0].upper() + plain[1:] if match.group()[0].isupper() else plain, text)
    return text


def repair(source, result, target):
    """Corrige en la traducción lo que se sabe que sale mal."""
    for rule in _rules(source, target):
        for wrong, right in rule.fixes:
            result = re.sub(rf"\b{wrong}\b", lambda match, right=right: right.capitalize()
                            if match.group()[0].isupper() else right, result, flags=re.IGNORECASE)
    return result
