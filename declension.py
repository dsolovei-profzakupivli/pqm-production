"""Controlled Ukrainian name declension for PQM document contexts.

Seven cases with reviewed overrides taking priority. Controlled personal and
legal-form rules preserve literal source names; uncertain forms stay unresolved.
"""
from __future__ import annotations

import csv
import os
import re
import shutil
import tempfile
import threading
from dataclasses import asdict, dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BOOTSTRAP_OVERRIDES_PATH = ROOT / "config" / "declension_overrides.csv"
SANDBOX_OVERRIDES = os.environ.get("PQM_SANDBOX") == "1"
PROD_OVERRIDES = os.environ.get("PQM_ENV") == "web" and not SANDBOX_OVERRIDES
DEFAULT_OVERRIDES_PATH = (Path(os.environ.get("PQM_DATA_DIR", "/var/data")) /
                          "declension_overrides.csv" if SANDBOX_OVERRIDES or PROD_OVERRIDES
                          else BOOTSTRAP_OVERRIDES_PATH)


def ensure_default_overrides() -> None:
    """Seed once; never use the deployable CSV as mutable server storage."""
    if not (SANDBOX_OVERRIDES or PROD_OVERRIDES):
        return
    if SANDBOX_OVERRIDES:
        import sandbox_runtime
        data, _, _ = sandbox_runtime.validate_environment()
    else:
        configured_data = Path(os.environ.get("PQM_DATA_DIR", "/var/data"))
        if configured_data.is_symlink():
            raise RuntimeError("STOP: PROD declension data directory is a symlink")
        data = configured_data.resolve()
    target = DEFAULT_OVERRIDES_PATH
    if target.parent.resolve() != data or target.is_symlink():
        raise RuntimeError("STOP: invalid persistent declension storage")
    if target.exists():
        return
    data.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=".declension-bootstrap-", dir=data)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            with BOOTSTRAP_OVERRIDES_PATH.open("rb") as source:
                shutil.copyfileobj(source, handle)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, target)  # Atomic create-if-absent; never replaces data.
        except FileExistsError:
            pass
    finally:
        temporary.unlink(missing_ok=True)
CASES = {"nominative":"Н", "genitive":"Р", "dative":"Д", "accusative":"З", "instrumental":"О", "locative":"М", "vocative":"К"}
ENTITY_TYPES = {"legal_entity", "fop", "person", "other"}
LEGAL_MARKERS = ("ТОВАРИСТВО", "ПІДПРИЄМСТВО", "ГОСПОДАРСТВО", "ТОВ ", "ТДВ ", "АТ ", "ПАТ ", "ПРАТ ", "ФГ ", "КП ", "ДП ", "КНП ", "ПП ", "МКСП")
_QUOTE_TRANSLATION = str.maketrans({
    '"': '"', "'": "'", "“": '"', "”": '"', "„": '"', "‟": '"',
    "«": '"', "»": '"', "‹": '"', "›": '"',
})


@dataclass(frozen=True)
class DeclensionResult:
    value: str
    status: str
    source: str
    original: str
    entity_type: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def normalize_lookup(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().translate(_QUOTE_TRANSLATION)).casefold()


def normalize_document_name(value: str) -> str:
    """Normalize paired outer name quotes for document presentation only.

    Apostrophes inside a legal name are deliberately left untouched.  This
    function does not mutate source data and is intentionally separate from
    the more permissive normalization used for override lookup.
    """
    text = str(value or "").strip()
    # Only one unambiguous outer pair; nested/mixed quotes remain untouched.
    if text.count('"') != 2 or any(c in text for c in '«»“”„‟‹›'):
        return text
    return re.sub(r'"([^"\r\n]+)"', lambda match: f"«{match.group(1)}»", text)


class OverrideStore:
    def __init__(self, path: str | Path = DEFAULT_OVERRIDES_PATH):
        self.path = Path(path)
        self._signature: tuple[int, int] | None = None
        self._rows: dict[tuple[str, str], dict[str, str]] = {}
        self._lock = threading.Lock()

    def _current_signature(self) -> tuple[int, int] | None:
        try:
            stat = self.path.stat()
            return stat.st_mtime_ns, stat.st_size
        except FileNotFoundError:
            return None

    def _reload_if_needed(self) -> None:
        if self.path == DEFAULT_OVERRIDES_PATH:
            ensure_default_overrides()
        signature = self._current_signature()
        if signature == self._signature:
            return
        with self._lock:
            signature = self._current_signature()
            if signature == self._signature:
                return
            rows: dict[tuple[str, str], dict[str, str]] = {}
            if signature is not None:
                with self.path.open("r", encoding="utf-8-sig", newline="") as handle:
                    for row in csv.DictReader(handle, delimiter=";"):
                        from declension_overrides import decode_forms
                        row=decode_forms(row)
                        entity_type = str(row.get("entity_type") or "other").strip().casefold()
                        original = str(row.get("original") or "").strip()
                        if entity_type not in ENTITY_TYPES or not original:
                            continue
                        rows[(entity_type, normalize_lookup(original))] = {
                            **{key: str(row.get(key) or "").strip() for key in (*CASES, "comment")},
                            "_storage_error": bool(row.get("storage_error")),
                        }
            self._rows = rows
            self._signature = signature

    def storage_error(self, original: str, entity_type: str) -> bool:
        self._reload_if_needed()
        key=normalize_lookup(original)
        row=self._rows.get((entity_type,key)) or self._rows.get(('other',key)) or {}
        return bool(row.get('_storage_error'))

    def form(self, original: str, entity_type: str, grammatical_case: str) -> str:
        self._reload_if_needed()
        key = normalize_lookup(original)
        row = self._rows.get((entity_type, key)) or self._rows.get(("other", key))
        return str((row or {}).get(grammatical_case) or "").strip()


DEFAULT_OVERRIDE_STORE = OverrideStore()


def infer_entity_type(original: str, identifier: str = "") -> str:
    upper = str(original or "").strip().upper()
    if "ФОП" in upper or "ФІЗИЧНА ОСОБА" in upper or "ПІДПРИЄМЕЦЬ" in upper:
        return "fop"
    if any(marker in upper for marker in LEGAL_MARKERS):
        return "legal_entity"
    digits = re.sub(r"\D", "", str(identifier or ""))
    if len(digits) == 8:
        return "legal_entity"
    if len(upper.split()) >= 2:
        return "person"
    return "other"


LEGAL_FORMS = {
 'ТОВАРИСТВО':('ТОВАРИСТВА','ТОВАРИСТВУ','ТОВАРИСТВО','ТОВАРИСТВОМ','ТОВАРИСТВІ','ТОВАРИСТВО'),
 'ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ':('ТОВАРИСТВА З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВУ З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВОМ З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВІ З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ'),
 'ТОВАРИСТВО З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ':('ТОВАРИСТВА З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВУ З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВО З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВОМ З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВІ З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ','ТОВАРИСТВО З ДОДАТКОВОЮ ВІДПОВІДАЛЬНІСТЮ'),
 'ФЕРМЕРСЬКЕ ГОСПОДАРСТВО':('ФЕРМЕРСЬКОГО ГОСПОДАРСТВА','ФЕРМЕРСЬКОМУ ГОСПОДАРСТВУ','ФЕРМЕРСЬКЕ ГОСПОДАРСТВО','ФЕРМЕРСЬКИМ ГОСПОДАРСТВОМ','ФЕРМЕРСЬКОМУ ГОСПОДАРСТВІ','ФЕРМЕРСЬКЕ ГОСПОДАРСТВО'),
}
for adjective in ('ПРИВАТНЕ','КОМУНАЛЬНЕ','ДЕРЖАВНЕ','КАЗЕННЕ','КОЛЕКТИВНЕ'):
    stem=adjective[:-1]
    LEGAL_FORMS[adjective+' ПІДПРИЄМСТВО']=(stem+'ОГО ПІДПРИЄМСТВА',stem+'ОМУ ПІДПРИЄМСТВУ',adjective+' ПІДПРИЄМСТВО',stem+'ИМ ПІДПРИЄМСТВОМ',stem+'ОМУ ПІДПРИЄМСТВІ',adjective+' ПІДПРИЄМСТВО')
for adjective in ('','ПРИВАТНЕ ','ПУБЛІЧНЕ '):
    endings=('ОГО','ОМУ','','ИМ','ОМУ','')
    prefix=[adjective[:-2]+ending+' ' if adjective and ending else adjective for ending in endings]
    LEGAL_FORMS[adjective+'АКЦІОНЕРНЕ ТОВАРИСТВО']=tuple(prefix[i]+v for i,v in enumerate(('АКЦІОНЕРНОГО ТОВАРИСТВА','АКЦІОНЕРНОМУ ТОВАРИСТВУ','АКЦІОНЕРНЕ ТОВАРИСТВО','АКЦІОНЕРНИМ ТОВАРИСТВОМ','АКЦІОНЕРНОМУ ТОВАРИСТВІ','АКЦІОНЕРНЕ ТОВАРИСТВО')))
LEGAL_ABBREVIATIONS=('ТОВ','ТЗОВ','ТДВ','ПП','АТ','ПАТ','ПРАТ','ФГ','КП','ДП','КНП','МКСП')

def _legal(original, grammatical_case):
    if grammatical_case=='nominative':return original
    quoted=re.search(r'"[^"«»“”„‟‹›\r\n]+"|«[^"«»“”„‟‹›\r\n]+»',original)
    if any(c in original for c in '\"«»“”„‟‹›'):
        if not quoted or any(c in original[:quoted.start()]+original[quoted.end():] for c in '\"«»“”„‟‹›'):return None
        outer=original[:quoted.start()].strip().upper()
        suffix=original[quoted.end():]
        if suffix.strip():return None
        proper=quoted.group(0)
    else:
        outer=original.strip().upper();proper=''
    if outer in LEGAL_ABBREVIATIONS:return outer+(' '+proper if proper else '')
    if not proper:
        for abbreviation in LEGAL_ABBREVIATIONS:
            if outer.startswith(abbreviation+' '):return original.strip().upper()
        for prefix in sorted(LEGAL_FORMS,key=len,reverse=True):
            if outer.startswith(prefix+' '):
                return LEGAL_FORMS[prefix][('genitive','dative','accusative','instrumental','locative','vocative').index(grammatical_case)]+' '+original.strip()[len(prefix)+1:]
    forms=LEGAL_FORMS.get(outer)
    if forms:return forms[('genitive','dative','accusative','instrumental','locative','vocative').index(grammatical_case)]+(' '+proper if proper else '')
    # Unknown forms require a reviewed override; no partial inflection of a name.
    return None


def _person(original: str, grammatical_case: str, is_fop: bool) -> str | None:
    if grammatical_case not in {"genitive", "accusative"}:
        return None
    value = original.strip().upper()
    fop = ("ФОП" in value or "ФІЗИЧНА ОСОБА" in value or "ПІДПРИЄМЕЦЬ" in value) if is_fop else False
    name = re.sub(r"^ФОП\s+", "", value, flags=re.I)
    name = re.sub(r"^ФІЗИЧНА\s+ОСОБА\s*-\s*ПІДПРИЄМЕЦЬ\s+", "", name, flags=re.I)
    name = re.sub(r"^ФІЗИЧНА\s+ОСОБА\s+ПІДПРИЄМЕЦЬ\s+", "", name, flags=re.I).strip()
    parts = re.split(r"\s+", name)
    if len(parts) < 2:
        return None
    last, first = parts[0], parts[1]
    middle = parts[2] if len(parts) > 2 else ""
    # Initial-only short names have no patronymic ending.  A clearly feminine
    # surname is sufficient for the narrow automatic short-name case.
    female = (any(middle.endswith(suffix) for suffix in ("НА", "НУ", "НІ", "ЇВНА"))
              or last.endswith(("СЬКА", "ЬКА", "ОВА", "ИНА", "ІНА")))
    if female:
        if grammatical_case == "genitive":
            if last.endswith("СЬКА"):
                last = re.sub(r"СЬКА$", "СЬКОЇ", last)
            elif last.endswith("ЬКА"):
                last = re.sub(r"ЬКА$", "ЬКОЇ", last)
            elif last.endswith("ОВА"):
                last = re.sub(r"ОВА$", "ОВОЇ", last)
            elif last.endswith(("ИНА", "ІНА")):
                last = re.sub(r"ИНА$", "ИНОЇ", last)
                last = re.sub(r"ІНА$", "ІНОЇ", last)
            elif last.endswith(("А", "Я")):
                last = last[:-1] + ("И" if last.endswith("А") else "Ї")
            first = re.sub(r"ІЯ$", "ІЇ", first) if first.endswith("ІЯ") else re.sub(r"Я$", "Ї", re.sub(r"А$", "И", first))
            if middle:
                middle = re.sub(r"НА$", "НИ", middle)
        else:
            if last.endswith("СЬКА"):
                last = re.sub(r"СЬКА$", "СЬКУ", last)
            elif last.endswith("ЬКА"):
                last = re.sub(r"ЬКА$", "ЬКУ", last)
            elif last.endswith("ОВА"):
                last = re.sub(r"ОВА$", "ОВУ", last)
            elif last.endswith(("ИНА", "ІНА")):
                last = re.sub(r"ИНА$", "ИНУ", last)
                last = re.sub(r"ІНА$", "ІНУ", last)
            elif last.endswith(("А", "Я")):
                last = last[:-1] + ("У" if last.endswith("А") else "Ю")
            first = re.sub(r"ІЯ$", "ІЮ", first) if first.endswith("ІЯ") else re.sub(r"Я$", "Ю", re.sub(r"А$", "У", first))
            if middle:
                middle = re.sub(r"НА$", "НУ", middle)
    else:
        if last.endswith(("ИЙ", "ІЙ")):
            last = last[:-2] + "ОГО"
        elif last.endswith(("ЕЙ", "АЙ", "ОЙ")):
            last = last[:-1] + "Я"
        elif last.endswith("ЕЦЬ"):
            last = last[:-3] + "ЦЯ"
        elif last.endswith("О"):
            last = last[:-1] + "А"
        elif last.endswith(("А", "Я")):
            last = last[:-1] + ("У" if grammatical_case == "accusative" else "И")
        elif last.endswith("Ь"):
            last = last[:-1] + "Я"
        elif not last.endswith(("ИХ", "Е", "І")):
            last += "А"
        if first == "МИКОЛА":
            first = "МИКОЛУ" if grammatical_case == "accusative" else "МИКОЛИ"
        elif first.endswith(("А", "Я")):
            ending = "У" if first.endswith("А") else "Ю"
            if grammatical_case == "genitive":
                ending = "И" if first.endswith("А") else "І"
            first = first[:-1] + ending
        elif first.endswith("ІЙ"):
            first = re.sub(r"ІЙ$", "ІЯ", first)
        elif first.endswith("Ь"):
            first = re.sub(r"Ь$", "Я", first)
        elif not first.endswith(("О", "Е")):
            first += "А"
        elif first.endswith("О"):
            first = first[:-1] + "А"
        if middle:
            middle = re.sub(r"ИЧ$", "ИЧА", middle)
    prefix = ""
    if fop:
        prefix = "ФІЗИЧНОЇ ОСОБИ-ПІДПРИЄМЦЯ " if grammatical_case == "genitive" else "ФІЗИЧНУ ОСОБУ-ПІДПРИЄМЦЯ "
    return (prefix + " ".join(part for part in (last, first, middle) if part)).strip().upper()


FOP_PREFIXES={'nominative':'ФІЗИЧНА ОСОБА — ПІДПРИЄМЕЦЬ','genitive':'ФІЗИЧНОЇ ОСОБИ — ПІДПРИЄМЦЯ','dative':'ФІЗИЧНІЙ ОСОБІ — ПІДПРИЄМЦЮ','accusative':'ФІЗИЧНУ ОСОБУ — ПІДПРИЄМЦЯ','instrumental':'ФІЗИЧНОЮ ОСОБОЮ — ПІДПРИЄМЦЕМ','locative':'ФІЗИЧНІЙ ОСОБІ — ПІДПРИЄМЦІ','vocative':'ФІЗИЧНА ОСОБО — ПІДПРИЄМЦЮ'}

def personal_name(original):
    return re.sub(r'^(?:ФОП\s+|ФІЗИЧНА\s+ОСОБА\s*[—–-]?\s*ПІДПРИЄМЕЦЬ\s+)','',original.strip().upper())

def _extended_person(original,case,is_fop):
    parts=personal_name(original).split()
    if len(parts)!=3 or any('.' in p or not re.fullmatch(r"[А-ЯІЇЄҐ’ʼ'\-]+",p) for p in parts):return None
    last,first,middle=parts
    female=middle.endswith('НА');male=middle.endswith('ИЧ')
    if not (female or male):return None
    if case in ('genitive','accusative'):
        value=_person(' '.join(parts),case,False)
        return (FOP_PREFIXES[case]+' '+value) if value and is_fop else value
    if case not in ('dative','instrumental','locative','vocative'):return None
    idx=('dative','instrumental','locative','vocative').index(case)
    def word(value,kind):
        if '-' in value:return None # Manual exception rather than a guessed compound.
        if kind=='middle':
            if female:return value[:-1]+('І','ОЮ','І','О')[idx]
            return value+('У','ЕМ','У','У')[idx]
        if female:
            if kind=='last':
                for ending in ('СЬКА','ЬКА','ОВА','ЕВА','ЄВА','ИНА','ІНА'):
                    if value.endswith(ending):return value[:-1]+('ІЙ','ОЮ','ІЙ','А')[idx]
                if not value.endswith(('А','Я')):return value
            if value.endswith('ІЯ'):return value[:-1]+('Ї','ЄЮ','Ї','Є')[idx]
            if value.endswith('А') and value[-2:] not in ('ГА','КА','ХА'):return value[:-1]+('І','ОЮ','І','О')[idx]
            if value.endswith('Я'):return value[:-1]+('І','ЕЮ','І','Е')[idx]
            return None
        if kind=='last' and value.endswith(('ИЙ','ІЙ')):
            return value[:-2]+('ОМУ','ИМ','ОМУ',value[-2:])[idx]
        if value.endswith('ІЙ'):return value[:-1]+('Ю','ЄМ','Ю','Ю')[idx]
        if value=='ОЛЕГ':return ('ОЛЕГОВІ','ОЛЕГОМ','ОЛЕГОВІ','ОЛЕЖЕ')[idx]
        if value.endswith('Ь'):return value[:-1]+('Ю','ЕМ','Ю','Ю')[idx]
        if value.endswith('О'):return value[:-1]+('ОВІ','ОМ','ОВІ','Е' if kind=='first' else 'О')[idx]
        if value.endswith('А'):return value[:-1]+('І','ОЮ','І','О')[idx]
        if value.endswith(('Й','Я','Е','І','У','Ю')):return None
        if kind=='last':return value+('ОВІ','ОМ','ОВІ','У')[idx]
        if value.endswith(('Г','К','Х','Ж','Ш','Ч','Щ')):return None
        return value+('ОВІ','ОМ','ОВІ','Е')[idx]
    declined=[word(v,k) for v,k in zip(parts,('last','first','middle'))]
    if any(v is None for v in declined):return None
    return (FOP_PREFIXES[case]+' ' if is_fop else '')+' '.join(declined)


def decline_name(original: str, entity_type: str, grammatical_case: str,
                 override_store: OverrideStore | None = None) -> DeclensionResult:
    original = str(original or "").strip()
    entity_type = str(entity_type or "other").strip().casefold()
    grammatical_case = str(grammatical_case or "").strip().casefold()
    if entity_type not in ENTITY_TYPES or grammatical_case not in CASES or not original:
        return DeclensionResult("", "unresolved", "unresolved", original, entity_type or "other")
    store = override_store or DEFAULT_OVERRIDE_STORE
    override = store.form(original, entity_type, grammatical_case)
    if override:
        return DeclensionResult(override, "resolved", "override", original, entity_type)
    if grammatical_case == "nominative":
        return DeclensionResult(original,"resolved","original",original,entity_type)
    if store.storage_error(original,entity_type):
        return DeclensionResult("","unresolved","storage_error",original,entity_type)
    if entity_type == "legal_entity":
        value = _legal(original, grammatical_case)
    elif entity_type in {"fop", "person"}:
        value = _extended_person(original, grammatical_case, entity_type == "fop")
        if value is None and grammatical_case in {"genitive","accusative"}:
            value = _person(original, grammatical_case, entity_type == "fop")
    else:
        value = None
    return DeclensionResult(value or "", "resolved" if value else "unresolved",
                            "automatic" if value else "unresolved", original, entity_type)


def decline_short_name(original: str, entity_type: str, grammatical_case: str,
                       override_store: OverrideStore | None = None) -> DeclensionResult:
    """Decline a canonical short name while preserving the literal FOP prefix."""
    original=str(original or '').strip()
    result=decline_name(original,entity_type,grammatical_case,override_store)
    if entity_type!='fop' or not re.match(r'^(ФОП\s|ФІЗИЧНА\s+ОСОБА)',original.upper()):
        return result
    full=personal_name(original).split()
    if len(full)==3 and all('.' not in part for part in full):
        result=decline_name(original,entity_type,grammatical_case,override_store)
        if result.status!='resolved':return result
        name=result.value
        for prefix in (*FOP_PREFIXES.values(),'ФІЗИЧНОЇ ОСОБИ-ПІДПРИЄМЦЯ','ФІЗИЧНУ ОСОБУ-ПІДПРИЄМЦЯ'):
            if name.startswith(prefix+' '):name=name[len(prefix)+1:];break
        name=re.sub(r'^(?:ФОП|ФІЗИЧН\w+\s+ОСОБ\w+\s*[—–-]?\s*ПІДПРИЄМ\w+)\s+','',name,flags=re.I)
        surname=name.split()[0]
        return DeclensionResult('ФОП '+surname+' '+full[1][0]+'.'+full[2][0]+'.',result.status,result.source,original,entity_type)
    # Existing initial-only override keys remain compatible. Never inflect initials.
    if result.source in {'override','storage_error'}:return result
    short_original=re.sub(r'^ФОП\s+','',original,flags=re.I)
    if re.search(r'\b[А-ЯІЇЄҐ]\.',short_original):
        surname=short_original.split()[0]
        if surname.endswith(('СЬКА','ЬКА','ОВА','ИНА','ІНА')):
            synthetic='ФОП '+surname+' ТЕСТОВА ТЕСТІВНА'
            value=_extended_person(synthetic,grammatical_case,False)
            if value:return DeclensionResult('ФОП '+value.split()[0]+' '+re.sub(r'\s+','',short_original[len(surname):]),'resolved','automatic',original,entity_type)
        return DeclensionResult('','unresolved','unresolved',original,entity_type)
    return result
