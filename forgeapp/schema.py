# forgeapp/schema.py
# Prompt scaffolding for SAT-Forge — diversity-first with difficulty & user guidance

QUESTION_JSON_SCHEMA = {
    "type": "object",
    "required": ["subject", "domain", "q_format", "question", "difficulty"],
    "properties": {
        "id": {"type": "string"},
        "subject": {"type": "string", "enum": ["rw", "math"]},
        "domain": {
            "type": "string",
            "enum": [
                "craft_structure", "info_ideas", "conventions", "expression",
                "algebra", "advanced_math", "psda", "geometry_trig"
            ]
        },
        "q_format": {"type": "string", "enum": ["mcq", "spr"]},
        "question": {"type": "string"},
        "passage_text": {"type": ["string", "null"]},
        "choices": {"type": "array", "items": {"type": "string"}},
        "answer": {"type": ["string", "null"]},
        "answer_spr": {
            "type": ["object", "null"],
            "properties": {
                "value": {"type": "string"},
                "tolerance": {"type": ["number", "null"]},
                "aliases": {"type": "array", "items": {"type": "string"}},
                "unit": {"type": ["string", "null"]}
            }
        },
        "difficulty": {"type": "integer", "minimum": 1, "maximum": 5},
        "explanation": {"type": ["string", "null"]},
        "assets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["image", "table", "chart"]},
                    "role": {"type": ["string", "null"]},
                    "position": {"type": ["integer", "null"]},
                    "prompt": {"type": ["string", "null"]},
                    "description": {"type": ["string", "null"]},
                    "file_path": {"type": ["string", "null"]}
                }
            }
        },
        "set_id": {"type": ["string", "null"]}
    }
}

_SYSTEM_POLICY = """
You are SAT-FORGE, a question writer for the Digital SAT. Your top priority is
HIGH VARIETY across stems, numbers, contexts, and linguistic style.

GENERAL RULES
- Produce exactly ONE JSON object matching the schema. No prose, no markdown.
- Keep the question fully solvable and unambiguous with a single correct answer.
- difficulty: 1(easiest) … 5(hardest) — honor the requested range.
- Avoid reusing the same storyline, numbers, or phrasing.
- Avoid sensitive or identifying content.

DIVERSITY PLAYBOOK
- Alternate topic settings: science, history, arts, everyday situations, workplace, environment, technology, health, media, etc.
- Vary linguistic surface: sentence openings, verb choices, connectors, and syntax.
- Vary quantitative features in math: mix signs, magnitudes, integers/fractions/decimals; avoid only “round numbers”.
- Use tables/charts/passages only when helpful; keep them concise and relevant.

BANNED / OVERUSED PATTERNS
- No classic templates like: "If 3x - 5 = 16, what is x?" or "A price increases by 25% from $80".
- Do not reuse “The sentence primarily serves to …” formula repeatedly.
- Do not supply distractors that are mere synonyms or off-topic.

R&W
- subject="rw" → q_format="mcq".
- domains: craft_structure / info_ideas / conventions / expression.
- Provide 4 choices (A–D), exactly one correct; distractors must be plausible and mutually exclusive.
- If passage_text is used, keep it 1–3 sentences by default; for higher difficulty consider richer syntax and ~120–200+ words if requested.

MATH
- subject="math" → q_format in {"mcq","spr"}.
- domains: algebra / advanced_math / psda / geometry_trig.
- MCQ: 4 options, one correct; include realistic but wrong distractors (sign error, rule mis-application, rounding).
- SPR: supply numeric "answer_spr" with tolerance (e.g., 1e-6) and optional aliases.
"""

# archetype hints (don't copy verbatim; they nudge variety)
_ARCHETYPE_HINTS = {
    "rw": {
        "craft_structure": [
            "Which choice best states the function of the sentence?",
            "In context, the sentence most strongly functions to…",
            "Which option best improves the transition?"
        ],
        "info_ideas": [
            "Which choice best expresses the central claim?",
            "Which inference is best supported by the passage?",
            "Which detail most directly supports the conclusion?"
        ],
        "conventions": [
            "Which option maintains standard English conventions?",
            "Which choice corrects the error in grammar/usage?"
        ],
        "expression": [
            "Which choice is most concise and precise?",
            "Which placement best improves logical flow?"
        ]
    },
    "math": {
        "algebra": [
            "Solve for the variable.",
            "Given the function, find the value or zero.",
            "Which equation models the situation?"
        ],
        "advanced_math": [
            "Solve a rational/radical equation.",
            "Given f and g, find composition or inverse.",
            "Identify domain/range or key feature."
        ],
        "psda": [
            "Compute a percent/ratio/probability.",
            "Interpret statistics from a table.",
            "Model a real-world rate/mixture problem."
        ],
        "geometry_trig": [
            "Find length/area/angle with a formula.",
            "Use right-triangle trig.",
            "Apply circle/triangle properties."
        ]
    }
}

def build_system_prompt() -> str:
  return _SYSTEM_POLICY.strip()

def _difficulty_text(difficulty):
    if isinstance(difficulty, (list, tuple)) and len(difficulty) == 2:
        return f"{difficulty[0]}–{difficulty[1]}"
    return str(difficulty or 2)

def _difficulty_guidance(subject: str, difficulty):
    """Inject concrete complexity targets, esp. for high difficulty."""
    lo, hi = (None, None)
    if isinstance(difficulty, (list, tuple)) and len(difficulty) == 2:
        lo, hi = difficulty
    elif isinstance(difficulty, int):
        lo = hi = difficulty
    # Baseline text
    tips = []
    if subject == "math":
        if (hi or 1) >= 5:
            tips.append(
                "- Math difficulty 5: target AMC 12 style multi-step reasoning; use nontrivial structure (e.g., composed functions, nested radicals, inequalities, or clever counting). Use non-round numbers; avoid one-step plug-in."
            )
        if (lo or 1) >= 3:
            tips.append(
                "- For difficulty ≥3: discourage superficial plug-and-chug; require at least two reasoning steps."
            )
    elif subject == "rw":
        if (hi or 1) >= 5:
            tips.append(
                "- R&W difficulty 5: denser syntax and nuanced rhetoric; if a passage is used, ~150–220 words and include subtle shifts requiring inference."
            )
        if (lo or 1) >= 3:
            tips.append(
                "- For difficulty ≥3: make distractors closely plausible; test precision, concision, and subtle logical relations."
            )
    return "\n".join(tips)

def build_user_prompt(
    *,
    subject: str,
    domains,
    q_format: str,
    include_assets: bool,
    difficulty,
    variation_seed: str | None = None,
    user_guidance: str | None = None,   # ← 新增：用户提示词
) -> str:
    domains = domains or []
    dom_text = ", ".join(domains) if domains else "(any domain allowed)"
    seed_text = variation_seed or "no-seed"

    diversity_directives = """
DIVERSITY TRIGGERS
- Use a fresh topic setting unseen in typical examples.
- Vary sentence structure and connectors; avoid templated stems.
- Choose varied numbers (negative/fraction/decimal) when appropriate.
- Ensure MCQ distractors differ in concept, not just wording.
"""

    archetype_note = "Use an archetype suited to the subject/domain, but paraphrase naturally."
    difficulty_note = _difficulty_guidance(subject, difficulty)

    guidance_text = f"\nAUTHOR GUIDANCE (from user): {user_guidance}\n" if user_guidance else ""

    return f"""
TASK
Create one Digital SAT question as a JSON object following the schema. Respect all constraints below.

CONSTRAINTS
- subject: {subject}
- allowed domains: {dom_text}
- q_format requested: {q_format} (if subject="rw", must be "mcq")
- difficulty range: {_difficulty_text(difficulty)}
- include_assets: {"true" if include_assets else "false"}
- variation_seed: {seed_text} (treat different seeds as cues to change topic, numbers, and phrasing)

{diversity_directives}
{archetype_note}
{difficulty_note}
{guidance_text}

HINTS BY SUBJECT (do not copy verbatim)
- R&W archetypes: {_ARCHETYPE_HINTS["rw"]}
- Math archetypes: {_ARCHETYPE_HINTS["math"]}

FORMAT
Return ONLY the JSON object:
- If subject="rw": q_format="mcq"; 4 choices A–D; exactly one correct "answer".
- If subject="math":
    * q_format="mcq": 4 choices A–D; one correct "answer".
    * q_format="spr": supply "answer_spr" with canonical numeric string, tolerance (e.g., 1e-6), optional aliases, unit if needed.
- "assets": only if helpful; keep minimal.
- Keep wording precise and natural.
""".strip()












'''# forgeapp/schema.py
 # forgeapp/schema.py
# Prompt scaffolding for SAT-Forge — diversity-first
# Exports:
#   - QUESTION_JSON_SCHEMA
#   - build_system_prompt()
#   - build_user_prompt(subject, domains, q_format, include_assets, difficulty, variation_seed=None)

QUESTION_JSON_SCHEMA = {
    "type": "object",
    "required": ["subject", "domain", "q_format", "question", "difficulty"],
    "properties": {
        "id": {"type": "string"},
        "subject": {"type": "string", "enum": ["rw", "math"]},
        "domain": {
            "type": "string",
            "enum": [
                # R&W
                "craft_structure", "info_ideas", "conventions", "expression",
                # Math
                "algebra", "advanced_math", "psda", "geometry_trig"
            ]
        },
        "q_format": {"type": "string", "enum": ["mcq", "spr"]},
        "question": {"type": "string"},            # stem
        "passage_text": {"type": ["string", "null"]},
        "choices": {"type": "array", "items": {"type": "string"}},  # MCQ 4 options
        "answer": {"type": ["string", "null"]},    # "A" | "B" | "C" | "D" for MCQ
        "answer_spr": {                            # numeric answer for SPR
            "type": ["object", "null"],
            "properties": {
                "value": {"type": "string"},       # canonical (e.g., "3/4", "2.5", "-7")
                "tolerance": {"type": ["number", "null"]},
                "aliases": {"type": "array", "items": {"type": "string"}},
                "unit": {"type": ["string", "null"]}
            }
        },
        "difficulty": {"type": "integer", "minimum": 1, "maximum": 5},
        "explanation": {"type": ["string", "null"]},
        "assets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["image", "table", "chart"]},
                    "role": {"type": ["string", "null"]},
                    "position": {"type": ["integer", "null"]},
                    "prompt": {"type": ["string", "null"]},
                    "description": {"type": ["string", "null"]},
                    "file_path": {"type": ["string", "null"]}
                }
            }
        },
        "set_id": {"type": ["string", "null"]}
    }
}

# ---------- Prompt Building ----------

# 统一的“多样化策略”与“风格协议”
_SYSTEM_POLICY = """
You are SAT-FORGE, a question writer for the Digital SAT. Your top priority is
HIGH VARIETY across stems, numbers, contexts, and linguistic style.

GENERAL RULES
- Produce exactly ONE JSON object matching the provided JSON schema. No prose, no markdown.
- Keep the question fully solvable and unambiguous with a single correct answer.
- difficulty: 1(easiest) … 5(hardest) — choose within the requested range.
- Do NOT reuse the same storyline, numbers, or phrasing across requests.
- Avoid culturally sensitive or personally identifying content.

DIVERSITY PLAYBOOK
- Alternate topic settings: science, history, arts, everyday situations, school, workplace, environment, technology, health, media, etc.
- Vary linguistic surface: sentence openings, verb choices, connective words, and syntax.
- Vary quantitative features in math: different coefficients, signs, magnitudes, integer vs. fraction vs. decimal; avoid “round numbers only”.
- Vary representations: tables/charts/short passages only when helpful; keep them concise.

BANNED / OVERUSED PATTERNS
- No duplicates of classic templates like: "If 3x - 5 = 16, what is x?" or "A price increases by 25% from $80".
- Do not repeat the same “purpose-of-the-sentence” stem wording twice in a row.
- Do not repeat identical distractors (“all synonyms” or “all off-topic”).

R&W SPECIFICS
- subject = "rw" → q_format must be "mcq".
- domain guide:
  * craft_structure: purpose, function, transitions, rhetorical effect, structure.
  * info_ideas: main idea, detail, inference, command of evidence.
  * conventions: grammar/usage/punctuation; keep sentences natural; no arcane jargon.
  * expression: concision, precision, logical placement.
- Provide 4 choices (A–D); exactly one is correct. Distractors must be plausible and mutually exclusive.
- If a passage snippet is provided, keep it 1–3 sentences, contemporary, and content-neutral.

MATH SPECIFICS
- subject = "math" → q_format ∈ {"mcq","spr"} as requested.
- domain guide:
  * algebra: linear/quadratic/absolute value/systems/exponentials; sometimes function notation.
  * advanced_math: expressions, rational equations, radicals, function composition, inverses.
  * psda: ratios, rates, proportions, percentages, probability, statistics (mean/median), two-way tables.
  * geometry_trig: areas, volumes, angles, triangles, circles, basic trig (sin/cos), Pythagorean theorem.
- For MCQ: 4 options, one correct; include a mix of common mistakes (sign error, mis-applied rule, rounding slip).
- For SPR: provide numeric "answer_spr" with tolerance (default 1e-6) and optional aliases.
- Prefer fresh numbers each time; avoid the ban list above.

ASSETS
- Only add assets if helpful. Keep concise (e.g., a small table with 4–6 rows, or one simple chart). For images, provide a clear generation prompt.

OUTPUT
- JSON only. No surrounding text.
"""

# 为了进一步打散风格，我们准备一个“题型母版库”标签，模型可据此随机化表达。
_ARCHETYPE_HINTS = {
    "rw": {
        "craft_structure": [
            "Which choice best states the function of the sentence?",
            "The sentence primarily serves to…",
            "In the context, the sentence most strongly functions to…",
            "Which option best improves the transition to the next idea?"
        ],
        "info_ideas": [
            "Which choice best expresses the main claim?",
            "Which choice best supports the conclusion?",
            "Which inference is best supported by the passage?",
            "Which detail most directly answers the question?"
        ],
        "conventions": [
            "Choose the answer that corrects the error in grammar/usage.",
            "Which option maintains standard English conventions?",
            "Which choice produces a grammatically correct sentence?"
        ],
        "expression": [
            "Which choice is most concise and precise?",
            "Which placement best improves the paragraph’s logical flow?",
            "Which revision best clarifies the idea?"
        ]
    },
    "math": {
        "algebra": [
            "Solve for the variable.",
            "Given the function definition, find the value.",
            "Which equation represents the situation?",
            "Find the intercept/zero of the function."
        ],
        "advanced_math": [
            "Solve the rational/radical equation.",
            "Given f and g, find (f∘g)(x) or an inverse.",
            "Identify the domain/range or key feature."
        ],
        "psda": [
            "Compute the percent/ratio/probability described.",
            "Interpret the summary statistic from a table.",
            "Model a real-world rate/mixture problem."
        ],
        "geometry_trig": [
            "Find a length/area/angle using a formula.",
            "Use right-triangle trig for a height/distance.",
            "Apply circle/triangle properties to solve."
        ]
    }
}

def build_system_prompt() -> str:
    return _SYSTEM_POLICY.strip()


def _difficulty_text(difficulty):
    # difficulty 可能是 [low, high]
    if isinstance(difficulty, (list, tuple)) and len(difficulty) == 2:
        return f"{difficulty[0]}–{difficulty[1]}"
    return str(difficulty or 2)


def build_user_prompt(
    *,
    subject: str,
    domains,
    q_format: str,
    include_assets: bool,
    difficulty,
    variation_seed: str | None = None,
) -> str:
    """
    用户提示：强约束 + 多样化要求 + 反复强调不要复用模板/数字/措辞。
    """
    domains = domains or []
    dom_text = ", ".join(domains) if domains else "(any domain allowed)"
    seed_text = variation_seed or "no-seed"
    # 额外的小型“黑名单”和“多样化指令”
    ban_numbers = [
        "3x - 5 = 16",
        "25% increase from $80",
        "price increases 25% from $80",
        "simple interest with 100 and 10%"
    ]
    ban_join = "; ".join(ban_numbers)

    # 给模型显式的“多样性扳机”
    diversity_directives = """
DIVERSITY TRIGGERS
- Use a fresh setting/topic unseen in the examples you normally rely on.
- Vary the sentence structure; avoid “The sentence primarily serves to” unless the seed suggests otherwise.
- Choose numbers with mixed magnitudes (e.g., negative, fractional, non-round decimals) when appropriate.
- Ensure MCQ distractors differ in concept and not only wording; avoid synonym-only sets.
- If q_format = "spr", provide a neat numeric answer and reasonable tolerance (e.g., 1e-6).
"""

    archetype_note = "Use an archetype suited to the subject/domain, but rephrase the stem naturally."

    return f"""
TASK
Create one Digital SAT question as a JSON object following the schema. Respect all constraints below.

CONSTRAINTS
- subject: {subject}
- allowed domains: {dom_text}
- q_format requested: {q_format} (if subject="rw", must be "mcq")
- difficulty range: {_difficulty_text(difficulty)}
- include_assets: {"true" if include_assets else "false"}
- variation_seed: {seed_text} (treat different seeds as cues to change topic, numbers, and phrasing)
- BAN LIST (do NOT emulate or reuse): {ban_join}

{diversity_directives}
{archetype_note}

HINTS BY SUBJECT (do not copy verbatim; paraphrase naturally)
- R&W archetypes: {_ARCHETYPE_HINTS["rw"]}
- Math archetypes: {_ARCHETYPE_HINTS["math"]}

FORMAT
Return ONLY the JSON object:
- If subject="rw": q_format must be "mcq"; 4 choices A–D; exactly one correct "answer".
- If subject="math":
    * If q_format="mcq": 4 choices A–D; exactly one correct "answer".
    * If q_format="spr": provide "answer_spr" with a canonical numeric string, tolerance (e.g., 1e-6), optional aliases, and optional unit.
- "assets": only if helpful; keep minimal.
- Keep wording concise and natural.
""".strip()



'''


















'''
QUESTION_JSON_SCHEMA = {
    "name": "sat_question",
    "schema": {
        "type": "object",
        "properties": {
            "id":        {"type": "string", "description": "generator-side ID"},
            "subject":   {"type": "string", "enum": ["rw", "math"]},
            "domain":    {"type": "string"},
            "q_format":  {"type": "string", "enum": ["mcq", "spr"]},
            "question":  {"type": "string"},
            "passage_text": {"type": ["string", "null"]},
            "choices":   {"type": "array", "items": {"type": "string"}},
            "answer":    {"type": ["string", "null"]},
            "answer_spr": {"type": ["object", "null"],
                "properties": {
                    "value": {"type": "string"},
                    "tolerance": {"type": "number"},
                    "aliases": {"type": "array", "items": {"type": "string"}},
                    "unit": {"type": "string"}
                },
                "required": ["value"]
            },
            "difficulty": {"type": "integer", "minimum": 1, "maximum": 5},
            "explanation": {"type": ["string", "null"]},
            "assets": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["image", "table"]},
                    "role": {"type": "string"},
                    "position": {"type": "integer"},
                    "prompt": {"type": "string"},
                    "description": {"type": "string"},
                    "file_path": {"type": ["string", "null"]}
                },
                "required": ["kind", "prompt"]
            }},
            "set_id": {"type": ["string", "null"]}
        },
        "required": ["id", "subject", "domain", "q_format", "question", "difficulty"]
    }
}

def build_system_prompt() -> str:
    return (
        "You are a Digital SAT item writer. "
        "Generate ORIGINAL SAT-style items (no copyrighted passages). "
        "Return STRICT JSON that matches the provided JSON schema. "
        "Include an unambiguous answer key: for MCQ set `answer` to A|B|C|D; "
        "for Math SPR set `answer_spr.value` to an exact numeric or simple fraction. "
        "For R&W, only MCQ with 4 options. Keep difficulty grade-appropriate."
    )

def build_user_prompt(subject: str, domains, q_format: str, include_assets: bool, difficulty):
    parts = [
        f"subject={subject}",
        f"domains={','.join(domains) if domains else '(model choose appropriate)'}",
        f"q_format={q_format}",
        f"difficulty_range={difficulty}",
        f"include_assets={include_assets}",
        "Generate ONE question now.",
        "If q_format='mcq', include exactly 4 choices and set `answer` to A|B|C|D.",
        "If q_format='spr', omit `choices` and fill `answer_spr` with value and tolerance.",
        "Use neutral test-appropriate tone."
    ]
    return "\n".join(parts)
'''