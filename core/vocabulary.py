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
    _rule(r"\bpull requests?\b", "pull request", "pull request", fixes=(
        (r"(?:solicitudes|peticiones) de (?:\w*(?:tir|trac|retir)\w*)", "pull requests"),
        (r"(?:solicitud|petición) de (?:\w*(?:tir|trac|retir)\w*)", "pull request"))),
    _rule(r"\bfork(?= (?:this|the|our|my) (?:\w+ )?(?:repo|repository|project)\b)", "fork", "hacer un fork de", "make a fork of"),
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
    _rule(r"(?<=\bkeeps )crashing\b|(?<=\bkeep )crashing\b", plain="closing unexpectedly"),
    _rule(r"\bunmute yourself\b", plain="turn on your microphone"),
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


# Textos sueltos de botones y menús, que sin contexto salen mal: «Home» no es
# «Casa». Los usan la rápida y la avanzada; al revés vale el primero que aparece.
_LABELS = """
Home=Inicio|File=Archivo|Edit=Editar|View=Ver|Save=Guardar|Save as=Guardar como|Save all=Guardar todo|Save changes=Guardar cambios
Open=Abrir|Open file=Abrir archivo|Open folder=Abrir carpeta|Close=Cerrar|Close all=Cerrar todo|Exit=Salir|Quit=Salir|Share=Compartir
Settings=Configuración|Preferences=Preferencias|Options=Opciones|Learn more=Más información|Read more=Leer más|Show more=Mostrar más
Show less=Mostrar menos|See all=Ver todo|View all=Ver todo|Out of stock=Agotado|Sign in=Iniciar sesión|Log in=Iniciar sesión
Login=Iniciar sesión|Sign up=Registrarse|Sign out=Cerrar sesión|Log out=Cerrar sesión|Logout=Cerrar sesión|Search=Buscar
Cancel=Cancelar|Delete=Eliminar|Remove=Quitar|Back=Atrás|Next=Siguiente|Previous=Anterior|Forward=Adelante|Done=Listo|Submit=Enviar
Send=Enviar|Reply=Responder|Forward message=Reenviar mensaje|Download=Descargar|Downloads=Descargas|Upload=Subir|Copy=Copiar|Paste=Pegar
Cut=Cortar|Undo=Deshacer|Redo=Rehacer|Select all=Seleccionar todo|Help=Ayuda|Tools=Herramientas|Window=Ventana|Print=Imprimir
Insert=Insertar|Select=Seleccionar|Show=Mostrar|Hide=Ocultar|Path=Ruta|Open with=Abrir con|Format=Formato|Terminal=Terminal|Run=Ejecutar|Debug=Depurar|Build=Compilar|Add to cart=Añadir al carrito
Checkout=Finalizar compra|Cart=Carrito|Buy now=Comprar ahora|Pricing=Precios|Dashboard=Panel|Billing=Facturación|Follow=Seguir
Following=Siguiendo|Followers=Seguidores|Like=Me gusta|Comment=Comentar|Comments=Comentarios|Notifications=Notificaciones
Subscribe=Suscribirse|Unsubscribe=Cancelar suscripción|Loading...=Cargando...|Loading…=Cargando…|OK=Aceptar|Yes=Sí|No=No|Apply=Aplicar
Accept=Aceptar|Decline=Rechazar|Reject=Rechazar|Accept all=Aceptar todo|Reject all=Rechazar todo|Confirm=Confirmar|Continue=Continuar
Skip=Omitir|Retry=Reintentar|Try again=Reintentar|Refresh=Actualizar|Reload=Recargar|Update=Actualizar|Updates=Actualizaciones
Install=Instalar|Uninstall=Desinstalar|Restart=Reiniciar|Shut down=Apagar|Sleep=Suspender|Reset=Restablecer|Clear=Borrar|Clear all=Borrar todo
Add=Añadir|New=Nuevo|New file=Nuevo archivo|New folder=Nueva carpeta|New tab=Nueva pestaña|New window=Nueva ventana|Create=Crear
Rename=Cambiar nombre|Move=Mover|Duplicate=Duplicar|Replace=Reemplazar|Find=Buscar|Filter=Filtrar|Sort=Ordenar|Sort by=Ordenar por
Import=Importar|Export=Exportar|Enable=Activar|Disable=Desactivar|Enabled=Activado|Disabled=Desactivado|On=Activado|Off=Desactivado
Start=Iniciar|Stop=Detener|Pause=Pausar|Resume=Reanudar|Play=Reproducir|Mute=Silenciar|Unmute=Activar sonido|Full screen=Pantalla completa
Fullscreen=Pantalla completa|Zoom in=Acercar|Zoom out=Alejar|Account=Cuenta|My account=Mi cuenta|Profile=Perfil|Password=Contraseña
Username=Nombre de usuario|User name=Nombre de usuario|Email=Correo electrónico|E-mail=Correo electrónico|Name=Nombre|First name=Nombre
Last name=Apellidos|Address=Dirección|Phone=Teléfono|Country=País|City=Ciudad|Language=Idioma|Theme=Tema|Dark=Oscuro|Light=Claro
General=General|Advanced=Avanzado|Appearance=Apariencia|Security=Seguridad|Privacy=Privacidad|Privacy policy=Política de privacidad
Terms of service=Condiciones del servicio|Terms of use=Condiciones de uso|About=Acerca de|About us=Sobre nosotros|Contact=Contacto
Contact us=Contacto|Support=Soporte|Feedback=Comentarios|Details=Detalles|Description=Descripción|Title=Título|Date=Fecha|Time=Hora
Size=Tamaño|Type=Tipo|Status=Estado|Actions=Acciones|Version=Versión|History=Historial|Recent=Recientes|Favorites=Favoritos
Bookmarks=Marcadores|Library=Biblioteca|Documents=Documentos|Pictures=Imágenes|Images=Imágenes|Videos=Vídeos|Music=Música|Files=Archivos
Folders=Carpetas|Recycle Bin=Papelera de reciclaje|Trash=Papelera|Inbox=Bandeja de entrada|Sent=Enviados|Drafts=Borradores|Spam=Spam
Messages=Mensajes|Calendar=Calendario|Today=Hoy|Yesterday=Ayer|Tomorrow=Mañana|Now=Ahora|Never=Nunca|Always=Siempre|All=Todo|None=Ninguno
Other=Otro|Error=Error|Warning=Advertencia|Success=Correcto|Failed=Error|Pending=Pendiente|Completed=Completado|In progress=En curso
Active=Activo|Inactive=Inactivo|Online=En línea|Offline=Sin conexión|Connected=Conectado|Disconnected=Desconectado|Available=Disponible
Unavailable=No disponible|Free=Gratis|Price=Precio|Total=Total|Order=Pedido|Orders=Pedidos|Payment=Pago|Shipping=Envío
Terms and conditions=Términos y condiciones|Forgot password?=¿Olvidaste tu contraseña?|Forgot your password?=¿Olvidaste tu contraseña?
Remember me=Recordarme|Get started=Empezar|Sign in with Google=Iniciar sesión con Google|Pull requests=Pull requests|Pull request=Pull request
Issues=Incidencias|Branches=Ramas|Release notes=Notas de la versión|What's new=Novedades|Dark mode=Modo oscuro|Light mode=Modo claro
"""
LABELS = {"es": dict(pair.split("=") for pair in _LABELS.strip().replace("\n", "|").split("|"))}
LABELS["en"] = {spanish: english for english, spanish in reversed(LABELS["es"].items())}
LABELS["en"] |= {"Ajustes": "Settings", "Borrar": "Delete", "Opciones": "Options", "Entrar": "Sign in",
                 "Acceder": "Sign in", "Volver": "Back", "Novedades": "What's new", "Ver más": "See more",
                 "Comentarios": "Comments", "Actualizar": "Update", "Error": "Error", "Nombre": "Name"}
LABELS = {target: {name.lower(): label for name, label in known.items()} for target, known in LABELS.items()}


def _rules(text, target):
    return [rule for rule in _RULES.get(target, ()) if enabled
            and rule.pattern.search(text) and (not rule.when or rule.when.search(text))]


def label(text, target):
    """Cómo se llama ese botón en el otro idioma, o None."""
    return LABELS.get(target, {}).get(text.strip().lower()) if enabled else None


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
