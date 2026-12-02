# -*- coding: utf-8 -*-
"""
zh_terms.py · 中文提问 → 英文检索词

为什么需要它：
  知识库与 PubMed 里的素材几乎都是英文；用户直接输入「CPAP 依从性与心血管结局」
  时，中文词在英文卡片上命中率是 0。这里做一张小而确定的术语表，把常见中文
  专业词换成英文检索词，不调用模型、不翻译整句，也不改写用户原问题。

边界：
  - 只做词级替换，不生成句子；
  - 没命中术语表的中文原样保留，不做猜测；
  - 报告标题仍用用户原问题，检索词只影响检索。
"""

from __future__ import annotations

import re

# 长词优先匹配，避免「睡眠」先吃掉「睡眠呼吸暂停」
TERMS = {
    "阻塞性睡眠呼吸暂停": "obstructive sleep apnea",
    "睡眠呼吸暂停": "sleep apnea",
    "多导睡眠监测": "polysomnography",
    "多导睡眠图": "polysomnography",
    "持续气道正压": "continuous positive airway pressure",
    "睡眠监测": "sleep monitoring",
    "睡眠质量": "sleep quality",
    "睡眠分期": "sleep staging",
    "可穿戴设备": "wearable device",
    "可穿戴": "wearable",
    "依从性": "adherence",
    "心血管": "cardiovascular",
    "高血压": "hypertension",
    "呼吸机": "positive airway pressure",
    "失眠": "insomnia",
    "老年人": "older adults",
    "成人": "adult",
    "儿童": "children",
    "肥胖": "obesity",
    "减重": "weight loss",
    "脑电": "EEG",
    "血氧": "oxygen saturation",
    "心率": "heart rate",
    "生活质量": "quality of life",
    "死亡率": "mortality",
    "风险": "risk",
    "居家": "home",
    "家庭": "home",
    "远程监测": "telemonitoring",
    "远程": "telemonitoring",
    "筛查": "screening",
    "诊断": "diagnosis",
    "治疗": "treatment",
    "疗效": "efficacy",
    "结局": "outcomes",
    "预后": "outcomes",
    "系统综述": "systematic review",
    "荟萃分析": "meta-analysis",
    "随机对照": "randomized controlled trial",
    "行业": "industry",
    "产业": "industry",
    "市场": "market",
    "调研": "research",
    "健康": "health",
    "成本": "cost",
    "保险": "insurance",
    "政策": "policy",
    "标准": "standard",
    "指南": "guideline",
    "证据": "evidence",
    "监测": "monitoring",
    "睡眠": "sleep",
    # 健康行业扩展（2026-12-02 新增）
    "制药": "pharmaceutical",
    "医药": "pharmaceutical",
    "药品": "drug",
    "医疗器械": "medical device",
    "医疗设备": "medical equipment",
    "生物技术": "biotechnology",
    "生物医药": "biopharmaceutical",
    "数字健康": "digital health",
    "远程医疗": "telemedicine",
    "互联网医疗": "digital health telemedicine",
    "精准医疗": "precision medicine",
    "基因检测": "genetic testing",
    "体外诊断": "in vitro diagnostics",
    "医疗信息化": "health IT",
    "医疗人工智能": "medical AI",
    "健康管理": "health management",
    "慢病管理": "chronic disease management",
    "居家护理": "home healthcare",
    "医疗保险": "health insurance",
    "商业保险": "commercial health insurance",
    "医保": "medical insurance",
    "医院管理": "hospital administration",
    "诊所": "clinic",
    "医院": "hospital",
    "招聘": "hiring recruitment",
    "入职": "job career entry",
    "就业": "employment",
    "岗位": "job position",
    "薪酬": "salary compensation",
    "人才": "talent workforce",
    "老龄化": "aging population",
    "长寿": "longevity",
    "抗衰老": "anti aging",
    "保健品": "dietary supplement",
    "功能食品": "functional food nutraceutical",
}

_ORDERED = sorted(TERMS, key=len, reverse=True)
_CJK = re.compile(r"[\u4e00-\u9fff]+")


def expand_terms(text: str) -> list[str]:
    """返回文本里命中的英文术语（去重保序），供本地检索扩展关键词。"""
    found, seen = [], set()
    for zh in _ORDERED:
        if zh in (text or ""):
            english = TERMS[zh]
            if english not in seen:
                seen.add(english)
                found.append(english)
    return found


def to_english_query(text: str) -> str:
    """把中文术语替换成英文检索词；没有命中任何术语时原样返回。"""
    original = (text or "").strip()
    if not original:
        return ""
    replaced = original
    for zh in _ORDERED:
        replaced = replaced.replace(zh, " {0} ".format(TERMS[zh]))
    if not re.search(r"[A-Za-z]", replaced):
        return original
    cleaned = _CJK.sub(" ", replaced)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,，。;；:：")
    return cleaned or original