"""Career-Persona-Matrix adapter for the platform workflow system.

The uploaded workflow was built as a LangGraph + Coze SDK project.  The main
platform already has an LLM dispatch layer and LangChain 0.3 memory stack, so
this module mirrors the workflow stages without forcing a dependency upgrade.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...ai.llm_service import llm_service
from ...models.models import SystemSetting, User


SUPPORTED_DATA_TYPES = {"chat_log", "resume_text", "search_query", "action_log"}
PERSONA_SCHEMA_VERSION = "Career-Persona-Matrix-v1.0"
MAX_SCORE = 100.0
DECAY_THRESHOLD_DAYS = 30
DECAY_RATE = 0.15

NOISE_ACTION_PATTERNS = {
    "click_homepage",
    "click_navbar",
    "click_logo",
    "click_footer",
    "click_empty_area",
    "page_scroll",
    "page_resize",
    "heartbeat",
    "session_ping",
    "mouse_move",
    "focus_lost",
    "focus_gain",
}

SKILL_CATALOG: dict[str, tuple[str, str]] = {
    "python": ("Python", "programming_language"),
    "java": ("Java", "programming_language"),
    "javascript": ("JavaScript", "programming_language"),
    "js": ("JavaScript", "programming_language"),
    "typescript": ("TypeScript", "programming_language"),
    "ts": ("TypeScript", "programming_language"),
    "go": ("Go", "programming_language"),
    "golang": ("Go", "programming_language"),
    "c++": ("C++", "programming_language"),
    "vue": ("Vue", "frontend_framework"),
    "react": ("React", "frontend_framework"),
    "fastapi": ("FastAPI", "backend_framework"),
    "django": ("Django", "backend_framework"),
    "spring": ("Spring Boot", "backend_framework"),
    "spring boot": ("Spring Boot", "backend_framework"),
    "sql": ("SQL", "database"),
    "mysql": ("MySQL", "database"),
    "postgresql": ("PostgreSQL", "database"),
    "redis": ("Redis", "database"),
    "docker": ("Docker", "devops_tool"),
    "k8s": ("Kubernetes", "container_orchestration_platform"),
    "kubernetes": ("Kubernetes", "container_orchestration_platform"),
    "pytorch": ("PyTorch", "machine_learning_framework"),
    "tensorflow": ("TensorFlow", "machine_learning_framework"),
    "机器学习": ("Machine Learning", "ai"),
    "深度学习": ("Deep Learning", "ai"),
    "大模型": ("Large Language Model", "ai"),
    "llm": ("Large Language Model", "ai"),
    "nlp": ("NLP", "ai"),
    "数据分析": ("Data Analysis", "data"),
    "数据挖掘": ("Data Mining", "data"),
    "产品经理": ("Product Management", "product"),
}

POSITION_KEYWORDS = [
    "后端工程师",
    "前端工程师",
    "算法工程师",
    "数据分析师",
    "数据科学家",
    "产品经理",
    "AI产品经理",
    "运维工程师",
    "测试工程师",
    "Java后端",
    "Go后端",
]

CITY_KEYWORDS = ["成都", "重庆", "北京", "上海", "深圳", "广州", "杭州", "武汉", "西安"]


def _persona_key(user_id: int) -> str:
    return f"persona_matrix:user:{user_id}"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _parse_json_object(text: str) -> dict[str, Any] | None:
    if not isinstance(text, str) or not text.strip():
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None


def _render_template(template: str, values: dict[str, Any]) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace("{{ " + key + " }}", str(value))
        rendered = rendered.replace("{{" + key + "}}", str(value))
    return rendered


def _load_llm_config(name: str) -> dict[str, Any]:
    path = Path(__file__).parent / "config" / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _route(data_type: str, raw_content: str) -> tuple[bool, str]:
    if data_type == "action_log":
        content = raw_content.strip().lower()
        if not content or any(content == p or content.startswith(p) for p in NOISE_ACTION_PATTERNS):
            return True, ""
        return False, "behavior"
    if data_type == "resume_text":
        return False, "resume"
    if data_type in {"search_query", "action_log"}:
        return False, "behavior"
    return False, "chat"


def _find_skills(text: str, confidence: float) -> list[dict[str, Any]]:
    lower = text.lower()
    found: dict[str, dict[str, Any]] = {}
    for token, (name, category) in SKILL_CATALOG.items():
        if token.lower() in lower or token in text:
            found[name] = {
                "name": name,
                "category": category,
                "confidence": confidence,
            }
    return list(found.values())


def _find_intents(text: str) -> dict[str, Any]:
    intents: dict[str, Any] = {}
    for position in POSITION_KEYWORDS:
        if position in text:
            intents["target_position"] = position
            break
    preferred_cities = [city for city in CITY_KEYWORDS if city in text]
    if preferred_cities:
        intents["preferred_cities"] = preferred_cities
        intents["target_city"] = preferred_cities[0]
    salary = re.search(r"(\d{1,3})\s*[kK千]\s*[-~到至]\s*(\d{1,3})\s*[kK千]", text)
    if salary:
        intents["salary_expectation_lower"] = salary.group(1)
        intents["salary_expectation_upper"] = salary.group(2)
    if "远程" in text:
        intents["work_mode"] = "remote"
    if any(word in text for word in ("实习", "校招", "求职", "找工作", "面试")):
        intents.setdefault("job_search_stage", "active")
    return intents


def _heuristic_extract(data_type: str, raw_content: str, route_branch: str, confidence: float) -> dict[str, Any]:
    skills = _find_skills(raw_content, confidence)
    intents = _find_intents(raw_content)

    if route_branch == "resume":
        return {
            "education": [],
            "work_experience": [],
            "projects": [],
            "hard_skills": skills,
            "demographics": {},
        }

    if route_branch == "behavior":
        skill_interests = [
            {
                "name": item["name"],
                "category": item["category"],
                "inferred_from": raw_content[:120],
                "confidence": confidence,
            }
            for item in skills
        ]
        return {
            "skill_interests": skill_interests,
            "career_signals": [
                {
                    "signal": raw_content[:120],
                    "type": "job_search" if any(w in raw_content for w in ("面试", "岗位", "招聘")) else "skill_learning",
                    "confidence": confidence,
                }
            ] if raw_content else [],
            "learning_stage": "intermediate" if any(w in raw_content for w in ("项目", "实战", "生产", "架构")) else "unknown",
            "interest_categories": sorted({item["category"] for item in skills}),
        }

    return {
        "career_intent": {**intents, "confidence": confidence} if intents else {},
        "soft_skills": [],
        "latent_preferences": [],
        "sentiment": {
            "overall_tone": "eager" if any(w in raw_content for w in ("想", "希望", "准备")) else "neutral",
            "intensity": 3,
            "key_emotions": [],
            "confidence": confidence,
        },
        "recent_goals": [],
        "hard_skills": skills,
    }


async def _llm_extract(data_type: str, raw_content: str, route_branch: str) -> dict[str, Any] | None:
    cfg_name = {
        "resume": "resume_parser_llm_cfg.json",
        "chat": "chat_intent_llm_cfg.json",
        "behavior": "behavior_inferencer_llm_cfg.json",
    }.get(route_branch)
    if not cfg_name:
        return None
    cfg = _load_llm_config(cfg_name)
    system_prompt = cfg.get("sp") or ""
    user_prompt = _render_template(
        cfg.get("up") or raw_content,
        {"raw_content": raw_content, "data_type": data_type},
    )
    llm_config = cfg.get("config") or {}
    # Provider/model are resolved by llm_service from admin runtime settings.
    response = await llm_service.chat(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=llm_config.get("temperature", 0.2),
        source="persona_matrix",
    )
    return _parse_json_object(response)


def _normalize_skill_name(name: str) -> tuple[str, str]:
    lower = (name or "").strip().lower()
    if lower in SKILL_CATALOG:
        return SKILL_CATALOG[lower]
    for token, item in SKILL_CATALOG.items():
        if token.lower() in lower:
            return item
    cleaned = name.strip()
    return cleaned, "other"


def _normalize_entities(extracted: dict[str, Any]) -> dict[str, Any]:
    normalized_skills: dict[str, dict[str, Any]] = {}
    normalized_intents: dict[str, Any] = {}
    raw_entities: dict[str, list[dict[str, Any]]] = {}

    def add_skill(item: Any) -> None:
        if isinstance(item, str):
            source_name = item
            confidence = 0.7
            category = ""
        elif isinstance(item, dict):
            source_name = item.get("name") or item.get("standard_name") or item.get("skill") or ""
            confidence = item.get("confidence", 0.7)
            category = item.get("category", "")
        else:
            return
        if not source_name:
            return
        standard, mapped_category = _normalize_skill_name(str(source_name))
        normalized_skills[standard] = {
            "name": standard,
            "original": source_name,
            "standard_name": standard,
            "category": category or mapped_category,
            "confidence": confidence if isinstance(confidence, (int, float)) else 0.7,
        }

    for key in ("hard_skills", "skill_interests", "skills"):
        value = extracted.get(key)
        if isinstance(value, list):
            for item in value:
                add_skill(item)

    career_intent = extracted.get("career_intent")
    if isinstance(career_intent, dict):
        for key, value in career_intent.items():
            if key != "confidence" and value not in ("", None, [], {}):
                normalized_intents[key] = value

    for key in ("soft_skills", "latent_preferences", "recent_goals"):
        value = extracted.get(key)
        if not isinstance(value, list):
            continue
        entity_key = "soft_skill" if key == "soft_skills" else key
        raw_entities[entity_key] = []
        for item in value:
            if isinstance(item, dict):
                name = item.get("name") or item.get("preference") or item.get("goal")
                if name:
                    raw_entities[entity_key].append({"name": name, "confidence": item.get("confidence", 0.6)})

    return {
        "normalized_skills": list(normalized_skills.values()),
        "normalized_intents": normalized_intents,
        "raw_entities": raw_entities,
    }


def _parse_timestamp(value: str) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        pass
    try:
        numeric = float(value)
        if numeric > 1e12:
            numeric /= 1000.0
        return dt.datetime.fromtimestamp(numeric, tz=dt.timezone.utc)
    except (ValueError, OSError):
        return None


def _flatten_normalized_entities(normalized: dict[str, Any], confidence: float) -> dict[str, dict[str, Any]]:
    tags: dict[str, dict[str, Any]] = {}
    now = _now_iso()

    for skill in normalized.get("normalized_skills") or []:
        if not isinstance(skill, dict):
            continue
        name = skill.get("standard_name") or skill.get("name")
        if not name:
            continue
        skill_conf = skill.get("confidence", confidence)
        if not isinstance(skill_conf, (int, float)):
            skill_conf = confidence
        tags[f"skill.{name}"] = {
            "value": name,
            "score": min(float(skill_conf) * 100, MAX_SCORE),
            "category": skill.get("category") or "other",
            "source": "career_persona_matrix",
            "updated_at": now,
        }

    intents = normalized.get("normalized_intents") or {}
    if isinstance(intents, dict):
        for key, value in intents.items():
            if value in ("", None, [], {}):
                continue
            tags[f"intent.{key}"] = {
                "value": ", ".join(value) if isinstance(value, list) else str(value),
                "score": confidence * 100,
                "source": "career_persona_matrix",
                "updated_at": now,
            }

    raw_entities = normalized.get("raw_entities") or {}
    if isinstance(raw_entities, dict):
        for dim_key, values in raw_entities.items():
            if not isinstance(values, list):
                continue
            for item in values:
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                item_conf = item.get("confidence", confidence)
                tags[f"{dim_key}.{item['name']}"] = {
                    "value": item["name"],
                    "score": float(item_conf if isinstance(item_conf, (int, float)) else confidence) * 100,
                    "source": dim_key,
                    "updated_at": now,
                }

    return tags


def _apply_decay(persona: dict[str, dict[str, Any]], timestamp: str) -> dict[str, dict[str, Any]]:
    current_dt = _parse_timestamp(timestamp) or dt.datetime.now(dt.timezone.utc)
    for tag in persona.values():
        if not isinstance(tag, dict):
            continue
        updated_at = _parse_timestamp(str(tag.get("updated_at") or ""))
        if not updated_at:
            continue
        if (current_dt - updated_at).days > DECAY_THRESHOLD_DAYS:
            score = tag.get("score", 0)
            if isinstance(score, (int, float)):
                tag["score"] = round(score * (1.0 - DECAY_RATE), 2)
                tag["decayed"] = True
                tag["decay_days"] = (current_dt - updated_at).days
    return persona


def _merge_tags(current_persona: dict[str, Any], new_tags: dict[str, dict[str, Any]], timestamp: str) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {
        key: dict(value) for key, value in current_persona.items() if isinstance(value, dict)
    }
    merged = _apply_decay(merged, timestamp)
    for key, value in new_tags.items():
        if key in merged:
            old_score = merged[key].get("score", 0)
            new_score = value.get("score", 0)
            if not isinstance(old_score, (int, float)):
                old_score = 0
            if not isinstance(new_score, (int, float)):
                new_score = 0
            merged[key].update(value)
            merged[key]["score"] = round(min(old_score + new_score, MAX_SCORE), 2)
        else:
            merged[key] = dict(value)
    return merged


def _build_final_persona(updated_persona: dict[str, dict[str, Any]]) -> dict[str, Any]:
    profile: dict[str, Any] = {
        "demographics": {},
        "education": [],
        "work_experience": [],
        "projects": [],
        "hard_skills": [],
        "soft_skills": [],
        "career_intent": {},
        "skill_interests": [],
    }
    meta: dict[str, Any] = {
        "tag_count": 0,
        "average_confidence": 0.0,
        "source_summary": [],
        "decayed_tags": [],
        "last_updated": _now_iso(),
    }
    matrix: dict[str, Any] = {
        "skill_matrix": {},
        "intent_matrix": {},
        "sentiment_timeline": [],
    }

    total_score = 0.0
    sources: set[str] = set()
    for tag_key, tag_value in updated_persona.items():
        if not isinstance(tag_value, dict):
            continue
        score = tag_value.get("score", 0.0)
        score = float(score) if isinstance(score, (int, float)) else 0.0
        source = str(tag_value.get("source") or "")
        value = tag_value.get("value", "")
        if source:
            sources.add(source)
        meta["tag_count"] += 1
        total_score += score

        if tag_value.get("decayed"):
            meta["decayed_tags"].append({
                "tag": tag_key,
                "decayed_score": score,
                "decay_days": tag_value.get("decay_days", 0),
            })

        if tag_key.startswith("skill."):
            skill_name = tag_key.split(".", 1)[1]
            category = str(tag_value.get("category") or "other")
            entry = {
                "name": skill_name,
                "score": score,
                "confidence": round(score / 100.0, 2),
                "source": source,
                "category": category,
            }
            profile["hard_skills"].append(entry)
            matrix["skill_matrix"].setdefault(category, []).append({
                "name": skill_name,
                "score": score,
                "confidence": round(score / 100.0, 2),
            })
        elif tag_key.startswith("intent."):
            intent_key = tag_key.split(".", 1)[1]
            profile["career_intent"][intent_key] = str(value)
            matrix["intent_matrix"][intent_key] = {
                "value": str(value),
                "score": score,
                "confidence": round(score / 100.0, 2),
            }
        elif tag_key.startswith("soft_skill."):
            profile["soft_skills"].append({
                "name": tag_key.split(".", 1)[1],
                "score": score,
                "confidence": round(score / 100.0, 2),
                "source": source,
            })
        else:
            profile["skill_interests"].append({
                "tag": tag_key,
                "value": str(value),
                "score": score,
                "source": source,
            })

    if meta["tag_count"]:
        meta["average_confidence"] = round(total_score / meta["tag_count"], 2)
    meta["source_summary"] = sorted(sources)

    return {
        "profile": profile,
        "meta": meta,
        "matrix": matrix,
        "schema_version": PERSONA_SCHEMA_VERSION,
        "generated_at": _now_iso(),
    }


def extract_core_tags(final_persona: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Convert final persona output back to incremental tags for the next run."""
    tags: dict[str, dict[str, Any]] = {}
    generated_at = final_persona.get("generated_at") or _now_iso()
    for skill in final_persona.get("profile", {}).get("hard_skills", []) or []:
        if not isinstance(skill, dict) or not skill.get("name"):
            continue
        tags[f"skill.{skill['name']}"] = {
            "value": skill["name"],
            "score": skill.get("score", 0),
            "source": skill.get("source", "career_persona_matrix"),
            "updated_at": generated_at,
            "category": skill.get("category", "other"),
        }
    for key, value in (final_persona.get("profile", {}).get("career_intent") or {}).items():
        score = (final_persona.get("matrix", {}).get("intent_matrix", {}).get(key) or {}).get("score", 50)
        tags[f"intent.{key}"] = {
            "value": str(value),
            "score": score,
            "source": "career_persona_matrix",
            "updated_at": generated_at,
        }
    return tags


async def run_persona_workflow(
    data_type: str,
    raw_content: str,
    timestamp: str | None = None,
    current_persona: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data_type = data_type if data_type in SUPPORTED_DATA_TYPES else "chat_log"
    raw_content = raw_content or ""
    timestamp = timestamp or _now_iso()
    current_persona = current_persona if isinstance(current_persona, dict) else {}

    is_noise, route_branch = _route(data_type, raw_content)
    if is_noise:
        final_persona = _build_final_persona(current_persona)
        final_persona["meta"]["noise_filtered"] = True
        return {
            "final_persona": final_persona,
            "updated_tags": current_persona,
            "route_branch": route_branch,
            "noise_filtered": True,
        }

    confidence = {"resume": 1.0, "chat": 0.8, "behavior": 0.7 if data_type == "search_query" else 0.4}.get(route_branch, 0.6)
    extracted = await _llm_extract(data_type, raw_content, route_branch)
    if not extracted:
        extracted = _heuristic_extract(data_type, raw_content, route_branch, confidence)
    normalized = _normalize_entities(extracted)
    new_tags = _flatten_normalized_entities(normalized, confidence)
    updated_tags = _merge_tags(current_persona, new_tags, timestamp)
    final_persona = _build_final_persona(updated_tags)
    return {
        "final_persona": final_persona,
        "updated_tags": updated_tags,
        "route_branch": route_branch,
        "noise_filtered": False,
        "extracted_entities": extracted,
        "normalized_entities": normalized,
    }


async def load_user_persona_tags(db: AsyncSession, user_id: int) -> dict[str, Any]:
    setting = await db.get(SystemSetting, _persona_key(user_id))
    if not setting or not isinstance(setting.value, dict):
        return {}
    tags = setting.value.get("tags", {})
    return tags if isinstance(tags, dict) else {}


async def save_user_persona(
    db: AsyncSession,
    user_id: int,
    final_persona: dict[str, Any],
    updated_tags: dict[str, Any],
) -> None:
    key = _persona_key(user_id)
    setting = await db.get(SystemSetting, key)
    value = {
        "tags": updated_tags,
        "final_persona": final_persona,
        "updated_at": _now_iso(),
    }
    if setting:
        setting.value = value
    else:
        db.add(SystemSetting(key=key, value=value))

    user = await db.get(User, user_id)
    if user:
        profile = final_persona.get("profile", {})
        intents = profile.get("career_intent") or {}
        skills = profile.get("hard_skills") or []
        if intents.get("target_position"):
            user.target_position = str(intents["target_position"])
        if intents.get("target_city"):
            user.target_city = str(intents["target_city"])
        elif intents.get("preferred_cities"):
            user.target_city = str(intents["preferred_cities"]).split(",")[0].strip("[]' ")
        skill_names = [s.get("name") for s in skills if isinstance(s, dict) and s.get("name")]
        if skill_names:
            # 保序合并：保留用户原有技能及其顺序，仅追加工作流新发现的技能，
            # 避免覆盖/重排用户手动填写的技能（否则 /auth/me 读回顺序会变）。
            existing = list(user.skills) if isinstance(user.skills, list) else []
            seen = {str(s).lower() for s in existing}
            merged = list(existing)
            for name in skill_names:
                if str(name).lower() not in seen:
                    merged.append(name)
                    seen.add(str(name).lower())
            user.skills = merged[:20]
        try:
            from ...ai import vector_store
            await vector_store.upsert(
                db,
                "user",
                user_id,
                vector_store.user_profile_text(user),
                commit=False,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[vector] persona upsert skip: {exc}")

    await db.commit()
