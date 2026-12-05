#!/usr/bin/env python3
"""Gera `library.schema.json` (formato da biblioteca de personagens) a partir
dos modelos Swift do app.

O `library.json` do iPad (e o backup exportado em Settings) é o contrato da
ficha com a web e o backend. O schema é gerado do código, não escrito à mão,
para que nunca divirja do que o decode do Swift realmente aceita:

- Codable sintetizado: todo campo não opcional é obrigatório no JSON, mesmo
  com valor padrão no struct (ver CLAUDE.md, seção 4).
- `T?`: opcional; o encode do Swift omite a chave quando é `nil`.
- Tipos com `init(from:)` próprio ficam em OVERRIDES, escritos à mão a partir
  do decode. Um `init(from:)` ou `CodingKeys` novo sem entrada lá faz o
  script falhar, de propósito.
- Date: ISO-8601 sem fração de segundo (`.iso8601` do JSONDecoder recusa
  "2026-10-05T12:00:00.000Z", o formato do `toISOString()` do JavaScript).

Uso:
  python Scripts/gen_library_schema.py            grava em ../thac0berry-data/schemas/
  python Scripts/gen_library_schema.py --check    só compara (CI); sai 1 se divergir
  --out CAMINHO                                   outro arquivo de saída
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
APP = os.path.join(ROOT, "THAC0berry.swiftpm")
SOURCES = [
    "Models/Character.swift",
    "Models/ActiveEffect.swift",
    "Models/SpellSheet.swift",
    "Models/Spell.swift",
]
DEFAULT_OUT = os.path.join(ROOT, "..", "thac0berry-data", "schemas", "library.schema.json")

DATE = {
    "type": "string",
    "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:?\d{2})$",
    "description": "ISO-8601 sem fração de segundo (JSONDecoder .iso8601).",
}
UUID = {
    "type": "string",
    "pattern": r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$",
}
DATA = {
    "type": "string",
    "contentEncoding": "base64",
    "pattern": r"^[A-Za-z0-9+/]*={0,2}$",
}
SCALARS = {
    "String": {"type": "string"},
    "Int": {"type": "integer"},
    "Double": {"type": "number"},
    "Bool": {"type": "boolean"},
    "Date": DATE,
    "UUID": UUID,
    "Data": DATA,
}

# Tipos com decode próprio: schema escrito a partir do init(from:).
OVERRIDES = {
    # Models/Character.swift, ProficiencyEntry.init(from:): tudo via
    # decodeIfPresent; `slots` aceita número ou texto (só os dígitos contam).
    "ProficiencyEntry": {
        "type": "object",
        "properties": {
            "id": UUID,
            "name": {"type": "string"},
            "slots": {"type": ["integer", "string"]},
            "checked": {"type": "boolean"},
            "target": {"type": ["string", "null"]},
            "matchedProficiencyID": {"type": ["string", "null"]},
        },
    },
    # Models/Character.swift, CharacterClass.init(from:): aceita qualquer
    # texto (desconhecido vira Fighter). O schema restringe aos valores do
    # enum mais os nomes antigos em português que o decode traduz.
    "CharacterClass": {
        "type": "string",
        "enum": [
            "Fighter", "Paladin", "Ranger", "Mage", "Cleric", "Druid", "Thief", "Bard", "Ninja",
            # Psionicist: classe nova feita primeiro na web (2026-10-06, decisão do
            # usuário). O CharacterClass do iPad ainda não tem o caso; o init(from:)
            # dele lê valor desconhecido como Fighter. Ver TODO.md (v1.101+).
            "Psionicist",
            # Anchorite (Domains of Dread, Ravenloft): também feita primeiro na web
            # (2026-10-10, GT4b R2); só aparece em campanhas com Ravenloft ligado.
            "Anchorite",
            # Gypsy (Domains of Dread, Ravenloft): idem (2026-10-12, GT4b R3).
            "Gypsy",
            "Guerreiro", "Paladino", "Patrulheiro", "Mago", "Clérigo", "Druida", "Ladino", "Bardo",
        ],
        "description": "Gravar só os valores em inglês; os em português são de bibliotecas antigas.",
    },
}

# Extensões feitas primeiro na web (decisão do usuário, 2026-10-06): campos que o
# Swift ainda não tem. O iPad atual ignora a chave ao ler (e a perde ao salvar);
# quando o iPad ganhar o campo, ele sai daqui e passa a ser gerado do modelo.
WEB_FIRST_DEFS = {
    # Conjuração vinda de um kit (2026-10-10, ajuste 6 da web): grimório e folhas
    # de magia para quem não é mago/sacerdote (ex.: Shinobi Mage). Os slots são
    # marcados à mão pelo jogador (decisão do usuário).
    "KitSpellcasting": {
        "type": "object",
        "required": [],
        "properties": {
            "arcane": {"anyOf": [{"type": "array", "items": {"type": "integer", "minimum": 0}}, {"type": "null"}],
                       "description": "Magia arcana: slots por círculo (índice 0 = 1º círculo); ausente/null = sem magia arcana."},
            "divine": {"anyOf": [{"type": "array", "items": {"type": "integer", "minimum": 0}}, {"type": "null"}],
                       "description": "Magia divina: slots por círculo (índice 0 = 1º círculo); ausente/null = sem magia divina."},
        },
    },
    # Bloco psiônico do Psionicist (Complete Psionics Handbook, cap. 1).
    "Psionics": {
        "type": "object",
        "required": [],
        "properties": {
            "pspMaxOverride": {"anyOf": [{"type": "integer"}, {"type": "null"}],
                               "description": "PSPs máximos escritos à mão; null = calculado pela Tabela 5."},
            "pspCurrent": {"anyOf": [{"type": "integer"}, {"type": "null"}],
                           "description": "PSPs atuais; null = cheio (igual ao máximo)."},
            "primaryDiscipline": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "disciplines": {"type": "array", "items": {"type": "string"},
                            "description": "Disciplinas com acesso (inclui a principal)."},
            "powers": {"type": "array", "items": {"$ref": "#/$defs/PsionicPowerEntry"}},
            "defenseModes": {"type": "array", "items": {"type": "string"}},
            "uses": {"type": "array", "items": {"$ref": "#/$defs/PsionicUse"},
                     "description": "Registro de usos (PSPs gastos), para o XP sugerido do relatório da sessão."},
            "edition": {"anyOf": [{"type": "string", "enum": ["original", "revised"]}, {"type": "null"}],
                        "description": "Versão dos poderes: original (CPsiH / Deck of Psionic Powers) ou revised (Skills & Powers); ausente = original."},
        },
    },
    "PsionicPowerEntry": {
        "type": "object",
        "required": ["id", "name"],
        "properties": {
            "id": {"type": "string"},
            "powerID": {"anyOf": [{"type": "string"}, {"type": "null"}],
                        "description": "id em psionic_powers.json; null = poder escrito à mão."},
            "name": {"type": "string"},
            "discipline": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "tier": {"anyOf": [{"type": "string"}, {"type": "null"}],
                     "description": "Science ou Devotion."},
            "enhanced": {"anyOf": [{"type": "boolean"}, {"type": "null"}],
                         "description": "Kit Untutored One: o wild talent repetiu este poder, que fica aprimorado — feito primeiro na web."},
        },
    },
    "PsionicUse": {
        "type": "object",
        "required": ["id", "date", "psp"],
        "properties": {
            "id": {"type": "string"},
            "date": {"type": "string", "description": "ISO-8601 sem fração de segundo."},
            "sessionID": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "power": {"type": "string"},
            "psp": {"type": "integer"},
        },
    },
}
WEB_FIRST_DEFS["ClassLevel"] = {
    "type": "object",
    "required": ["characterClass", "level"],
    "properties": {
        "characterClass": {"$ref": "#/$defs/CharacterClass"},
        "level": {"type": "integer"},
    },
}

WEB_FIRST_PROPERTIES = {
    "PlayerCharacter": {
        # Companheiros animais (2026-12-04, web primeiro): druida, ranger ou quem tiver.
        "companions": {
            "anyOf": [{"type": "array", "items": {"$ref": "#/$defs/Companion"}}, {"type": "null"}],
            "description": "Companheiros animais do personagem (Animal Friendship, Find Companion, seguidor do ranger...); ausente = nenhum — feito primeiro na web.",
        },
        # Multiclasse (2026-10-07, thac0berry-web/docs/multiclasse.md): a classe
        # principal continua em characterClass/level; aqui ficam as outras.
        "multiClasses": {
            "anyOf": [{"type": "array", "items": {"$ref": "#/$defs/ClassLevel"}}, {"type": "null"}],
            "description": "Outras classes de um multiclasse (semi-humanos), com o nível de cada uma; ausente = classe única.",
        },
        "lastAppliedMultiClasses": {
            "anyOf": [{"type": "array", "items": {"$ref": "#/$defs/ClassLevel"}}, {"type": "null"}],
            "description": "Retrato do motor de consequências: as outras classes no último estado revisado.",
        },
        # Classe dupla (2026-10-07, MC4 em thac0berry-web/docs/multiclasse.md): a
        # classe atual continua em characterClass/level; aqui ficam as anteriores,
        # congeladas no nível em que o personagem as deixou.
        "formerClasses": {
            "anyOf": [{"type": "array", "items": {"$ref": "#/$defs/ClassLevel"}}, {"type": "null"}],
            "description": "Classes anteriores de um personagem de classe dupla (humanos), na ordem em que foram deixadas, com o nível em que congelaram; ausente = sem classe dupla.",
        },
        "lastAppliedFormerClasses": {
            "anyOf": [{"type": "array", "items": {"$ref": "#/$defs/ClassLevel"}}, {"type": "null"}],
            "description": "Retrato do motor de consequências: as classes anteriores no último estado revisado.",
        },
        "kitSpellcasting": {
            "anyOf": [{"$ref": "#/$defs/KitSpellcasting"}, {"type": "null"}],
            "description": "Conjuração vinda de um kit (grimório e folhas de magia sem ser mago/sacerdote), com os slots à mão; ausente = nenhuma.",
        },
        "psionics": {
            "anyOf": [{"$ref": "#/$defs/Psionics"}, {"type": "null"}],
            "description": "Bloco psiônico do Psionicist (feito primeiro na web, 2026-10-06; o iPad ainda não tem).",
        },
        # Tribo de Vistani (2026-10-17; entrou direto no schema do thac0berry-data,
        # sem passar por aqui — trazida em 2026-10-24 para o gerador bater).
        "vistaniTribe": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "Tribo de Vistani (Domains of Dread, Table 68; só faz sentido com a raça \"Half-Vistani\") — feito primeiro na web.",
        },
        # Ajuste racial à escolha (2026-11-28; entrou direto no schema do
        # thac0berry-data — trazido em 2026-12-04 para o gerador bater).
        "raceAbilityChoice": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "Atributo escolhido no ajuste à escolha da raça (\"+1 DEX or CON\" do Stout Halfling: \"DEX\", \"CON\"...); ausente = a primeira opção — feito primeiro na web.",
        },
    },
    # Wild Talent usável na web (2026-12-04): PSPs atuais e versão dos poderes.
    "WildTalent": {
        "pspCurrent": {"anyOf": [{"type": "integer"}, {"type": "null"}],
                       "description": "PSPs atuais do wild talent; ausente/null = cheio — feito primeiro na web."},
        "edition": {"anyOf": [{"type": "string", "enum": ["original", "revised"]}, {"type": "null"}],
                    "description": "Versão dos poderes: original (CPsiH / Deck) ou revised (Skills & Powers); ausente = original — feito primeiro na web."},
    },
    # Proficiência bônus (2026-10-24): de onde ela veio, para sair junto com o
    # kit/raça/tribo e não contar slots. Ausente = comprada pelo jogador.
    "ProficiencyEntry": {
        "grantedBy": {
            "anyOf": [{"$ref": "#/$defs/ProficiencyGrant"}, {"type": "null"}],
            "description": "Origem de uma proficiência bônus (kit, raça ou tribo); ausente/null = comprada pelo jogador.",
        },
    },
    # Item mágico criado pelo mestre ou pelo jogador (2026-10-24; tabela
    # custom_magic_item no backend): a linha guarda o id, a versão e uma cópia
    # do item, para a ficha ficar legível sem o banco (backup, iPad, impressão).
    "QuantifiedItem": {
        "customItem": {
            "anyOf": [{"$ref": "#/$defs/CustomItemSnapshot"}, {"type": "null"}],
            "description": "Item mágico criado (mestre ou jogador): id e versão em custom_magic_item e a cópia dos dados; ausente/null = item do livro ou digitado.",
        },
        # Bônus de AC dos itens mágicos (2026-10-24, web primeiro).
        "acBonus": {
            "type": ["integer", "null"],
            "description": "Bônus de AC do item (+2 = AC 2 melhor), digitado ou corrigido pelo jogador; ausente/null = o sugerido (item criado, ou o +N do nome de armadura, escudo ou item de proteção).",
        },
        "worn": {
            "type": ["boolean", "null"],
            "description": "Item em uso (o bônus de AC conta); false = guardado; ausente/null = em uso.",
        },
    },
}

WEB_FIRST_DEFS["CustomMagicItemData"] = {
    "type": "object",
    "required": ["name"],
    "properties": {
        "name": {"type": "string"},
        "category": {"type": "string", "description": "Categoria do compêndio (Weapon, Armor/Shield, Ring, Potion/Oil, Scroll/Book, Rod/Staff/Wand, Miscellaneous)."},
        "summary": {"type": "string"},
        "description": {"type": "string"},
        "xpValue": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "goldValue": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "charges": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "attackBonus": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "damageBonus": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "acBonus": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "saveBonus": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "basedOn": {"anyOf": [{"type": "string"}, {"type": "null"}], "description": "Id do item do livro de que foi copiado, se houver."},
    },
}

WEB_FIRST_DEFS["CustomItemSnapshot"] = {
    "type": "object",
    "required": ["id", "version", "data"],
    "properties": {
        "id": {"type": "string", "description": "Id em custom_magic_item."},
        "version": {"type": "integer", "description": "Versão do item quando a cópia foi feita."},
        "data": {"$ref": "#/$defs/CustomMagicItemData"},
    },
}

WEB_FIRST_DEFS["ProficiencyGrant"] = {
    "type": "object",
    "required": ["kind", "name"],
    "properties": {
        "kind": {"type": "string", "enum": ["kit", "race", "tribe"]},
        "name": {"type": "string", "description": "Nome do kit, da raça ou da tribo que deu a proficiência."},
    },
}

# Companheiro animal: os números vêm copiados do compêndio de monstros (ou à mão),
# para ajustar cada animal sem mudar o monstro.
def _optional(kind, description=None):
    schema = {"anyOf": [{"type": kind}, {"type": "null"}]}
    if description:
        schema["description"] = description
    return schema


WEB_FIRST_DEFS["Companion"] = {
    "type": "object",
    "required": ["id", "name", "hitPointsMax", "hitPointsCurrent"],
    "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "species": _optional("string"),
        "monsterID": _optional("string", "Id no compêndio de monstros; ausente/null = escrito à mão."),
        "variant": _optional("string", "Nome da variante do monstro, quando há mais de uma."),
        "origin": {"anyOf": [{"type": "string", "enum": ["friendship", "find", "follower", "other"]}, {"type": "null"}],
                   "description": "Animal Friendship, Find Companion, seguidor do ranger ou outro."},
        "hitPointsMax": {"type": "integer"},
        "hitPointsCurrent": {"type": "integer"},
        "armorClass": _optional("integer"),
        "hitDice": _optional("string", "Como no livro (\"4+4\")."),
        "hitDiceValue": _optional("number", "Dados de vida que contam no limite do Animal Friendship."),
        "thac0": _optional("integer"),
        "movement": _optional("string"),
        "attacks": _optional("string"),
        "damage": _optional("string"),
        "specialAttacks": _optional("string"),
        "specialDefenses": _optional("string"),
        "size": _optional("string"),
        "intelligence": _optional("string"),
        "tricks": {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}], "description": "Truques e tarefas ensinados."},
        "notes": _optional("string"),
    },
}

ROOTS = ["Campaign", "PlayerCharacter"]

# Campos não opcionais que o decode aceita ausentes (`DefaultEmptyArray` ou
# `decodeIfPresent ?? padrão` numa extensão, que o parser não vê): ficam fora
# de `required` e levam o padrão em `default` (a web preenche ao importar e
# mantém o tipo obrigatório).
DEFAULTED = {("PlayerCharacter", "wizardSpellbook"): [], ("SpellSlot", "orderKey"): 0}


def strip_code(line):
    """Tira literais de texto e comentário de linha, para contar chaves."""
    line = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
    return line.split("//", 1)[0]


class Decl:
    def __init__(self, kind, name, header):
        self.kind = kind          # "struct" ou "enum"
        self.name = name
        self.header = header
        self.props = []           # (nome, tipo, doc)
        self.cases = []           # (nome, valor bruto)
        self.custom_decode = False
        self.coding_keys = False


def parse(text, decls):
    lines = text.split("\n")
    stack = []   # (Decl ou None, profundidade em que o corpo começa)
    depth = 0
    doc = []
    for raw in lines:
        stripped = raw.strip()
        code = strip_code(raw)
        current = stack[-1][0] if stack else None
        body_depth = stack[-1][1] if stack else None
        opened_decl = None

        if stripped.startswith("///"):
            doc.append(stripped[3:].strip())
        elif stripped and not stripped.startswith("//") and not stripped.startswith("@"):
            m = re.match(r"^\s*(?:private |fileprivate )?(struct|enum) (\w+)\s*(:[^{]*)?\{", code)
            if m and (current is None or depth == body_depth):
                parent = current.name + "." if current else ""
                opened_decl = Decl(m.group(1), parent + m.group(2), m.group(3) or "")
                decls[opened_decl.name] = opened_decl
                if current:
                    decls.setdefault(current.name + "#nested", {})[m.group(2)] = opened_decl.name
            elif current and depth == body_depth:
                if "init(from decoder" in code:
                    current.custom_decode = True
                if re.search(r"enum CodingKeys", code):
                    current.coding_keys = True
                if current.kind == "struct":
                    pm = re.match(r"^\s*(?:var|let) (\w+)\s*(?::\s*([^={]+?))?\s*(=\s*([^{]+))?$", code.rstrip())
                    if pm and "static" not in code.split("var")[0]:
                        name, typ, default = pm.group(1), pm.group(2), pm.group(4)
                        if typ is None:
                            im = re.match(r"^\s*(\w+)\(\)\s*$", default or "")
                            if not im:
                                sys.exit(f"tipo não inferível: {current.name}.{name} = {default}")
                            typ = im.group(1)
                        current.props.append((name, typ.strip(), doc_text(doc)))
                elif current.kind == "enum":
                    # `case a`, `case a, b` ou `case a = "Texto"` (valor bruto
                    # lido da linha original, já que strip_code apaga textos).
                    if re.match(r"^\s*case \w", code):
                        body = raw.split("//", 1)[0].split("case", 1)[1]
                        for part in body.split(","):
                            pv = re.match(r'^\s*(\w+)\s*(?:=\s*"([^"]*)")?\s*$', part)
                            if not pv:
                                sys.exit(f"case não reconhecido em {current.name}: {raw.strip()}")
                            value = pv.group(2) if pv.group(2) is not None else pv.group(1)
                            current.cases.append((pv.group(1), value))
            if not stripped.startswith("///"):
                doc = []

        if opened_decl:
            stack.append((opened_decl, depth + 1))
        depth += code.count("{") - code.count("}")
        while stack and depth < stack[-1][1]:
            stack.pop()


def doc_text(doc):
    """Primeiro parágrafo do comentário de documentação."""
    para = []
    for line in doc:
        if not line:
            if para:
                break
            continue
        para.append(line)
    return " ".join(para)


def split_top(s, sep):
    level = 0
    for i, ch in enumerate(s):
        if ch in "[<(":
            level += 1
        elif ch in "]>)":
            level -= 1
        elif ch == sep and level == 0:
            return s[:i], s[i + 1:]
    return None


class Builder:
    def __init__(self, decls):
        self.decls = decls
        self.defs = {}

    def resolve(self, name, scope):
        if scope:
            nested = self.decls.get(scope + "#nested", {})
            if name in nested:
                return nested[name]
        if name in self.decls:
            return name
        sys.exit(f"tipo desconhecido: {name} (em {scope})")

    def type_schema(self, typ, scope):
        typ = typ.strip()
        if typ.endswith("?"):
            inner = self.type_schema(typ[:-1], scope)
            return {"anyOf": [inner, {"type": "null"}]}
        if typ.startswith("[") and typ.endswith("]"):
            body = typ[1:-1]
            kv = split_top(body, ":")
            if kv:
                key, value = kv[0].strip(), kv[1]
                obj = {"type": "object", "additionalProperties": self.type_schema(value, scope)}
                if key == "Int":
                    # JSONEncoder grava chave Int como texto: {"3": "..."}
                    obj["propertyNames"] = {"pattern": r"^-?\d+$"}
                elif key != "String":
                    sys.exit(f"dicionário com chave {key} não suportado")
                return obj
            return {"type": "array", "items": self.type_schema(body, scope)}
        m = re.match(r"^Set<(.+)>$", typ)
        if m:
            return {"type": "array", "items": self.type_schema(m.group(1), scope), "uniqueItems": True}
        if typ in SCALARS:
            return dict(SCALARS[typ])
        name = self.resolve(typ, scope)
        self.define(name)
        return {"$ref": f"#/$defs/{name}"}

    def define(self, name):
        if name in self.defs:
            return
        self.defs[name] = None  # reserva (tipos recursivos)
        if name in OVERRIDES:
            self.defs[name] = OVERRIDES[name]
            return
        d = self.decls[name]
        if d.custom_decode or d.coding_keys:
            sys.exit(f"{name} tem init(from:) ou CodingKeys próprios: escreva a entrada em OVERRIDES")
        if d.kind == "enum":
            if "String" not in d.header or "Codable" not in d.header:
                sys.exit(f"enum {name} não é String + Codable")
            self.defs[name] = {"type": "string", "enum": [v for _, v in d.cases]}
            return
        if "Codable" not in d.header:
            sys.exit(f"struct {name} não é Codable")
        props, required = {}, []
        for prop, typ, doc in d.props:
            schema = self.type_schema(typ, name)
            if doc:
                schema = {**schema, "description": doc}
            if (name, prop) in DEFAULTED:
                schema = {**schema, "default": DEFAULTED[(name, prop)]}
            elif not typ.endswith("?"):
                required.append(prop)
            props[prop] = schema
        self.defs[name] = {"type": "object", "required": required, "properties": props}


def build():
    decls = {}
    for rel in SOURCES:
        with open(os.path.join(APP, rel), encoding="utf-8") as f:
            parse(f.read(), decls)
    b = Builder(decls)
    for r in ROOTS:
        b.define(r)
    for name, props in WEB_FIRST_PROPERTIES.items():
        b.defs[name]["properties"].update(props)
    b.defs.update(WEB_FIRST_DEFS)
    defs = {k: b.defs[k] for k in sorted(b.defs)}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://thac0berry/schemas/library.schema.json",
        "title": "Biblioteca de personagens (library.json e backup)",
        "description": (
            "GERADO por thac0berry-ipad/Scripts/gen_library_schema.py a partir de "
            "Models/Character.swift, ActiveEffect.swift, SpellSheet.swift e "
            "Store/CharacterLibrary.swift (LibraryData). Não edite à mão. "
            "Itens de campaigns/characters que não batem com o schema são "
            "descartados pelo iPad (LossyArray), um por um."
        ),
        "type": "object",
        "properties": {
            "schemaVersion": {
                "type": "integer",
                "description": "CharacterLibrary.currentSchemaVersion; ausente = 0. Maior que o do app: abre só para leitura.",
            },
            "campaigns": {"type": "array", "items": {"$ref": "#/$defs/Campaign"}},
            "characters": {"type": "array", "items": {"$ref": "#/$defs/PlayerCharacter"}},
            "favoriteSpellIDs": {"anyOf": [{"type": "array", "items": {"type": "string"}, "uniqueItems": True}, {"type": "null"}]},
            "defaultNotebookPaperStyle": {"anyOf": [{"$ref": "#/$defs/NotebookPaperStyle"}, {"type": "null"}]},
        },
        "$defs": defs,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()
    text = json.dumps(build(), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        try:
            with open(args.out, encoding="utf-8") as f:
                current = f.read()
        except FileNotFoundError:
            current = None
        if current != text:
            print(f"DIFERE {args.out}: rode python Scripts/gen_library_schema.py e leve o resultado ao thac0berry-data")
            return 1
        print(f"OK {args.out}")
        return 0
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"gravado {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
