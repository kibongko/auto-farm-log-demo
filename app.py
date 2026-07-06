import os
from datetime import datetime, date
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

import pandas as pd
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, PageBreak

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "outputs"
UPLOAD_DIR = BASE_DIR / "uploads"
DIARY_CSV = DATA_DIR / "diaries.csv"
PHOTO_CSV = DATA_DIR / "photos.csv"

APP_TITLE = "팜로그AI 데모"
DEFAULT_FARMS = ["대전팜", "후레쉬랩 테스트팜"]
DEFAULT_ZONES = ["A구역", "B구역", "버섯구역", "허브·화훼구역"]
DEFAULT_CROPS = ["쪽파", "부추", "유럽상추", "허브", "화훼", "양송이버섯"]
WORK_ITEMS = ["관수", "양액 보충", "pH 보정", "EC 점검", "LED 점검", "수확", "청소", "병해충 확인", "시설 점검", "체험 프로그램 운영"]
TIME_SLOTS = ["09:00", "12:00", "15:00", "18:00"]

METRICS = {
    "temperature": {"label": "온도", "avg_key": "temperature_avg", "unit": "℃", "default": [21.8, 23.1, 24.0, 22.7], "step": 0.1},
    "humidity": {"label": "습도", "avg_key": "humidity_avg", "unit": "%", "default": [68.0, 65.0, 63.0, 66.0], "step": 0.1},
    "co2": {"label": "CO₂", "avg_key": "co2_avg", "unit": "ppm", "default": [720.0, 760.0, 800.0, 780.0], "step": 1.0},
    "light": {"label": "조도", "avg_key": "light_avg", "unit": "μmol/m²/s", "default": [160.0, 180.0, 190.0, 170.0], "step": 1.0},
    "ec": {"label": "EC", "avg_key": "ec_avg", "unit": "", "default": [1.7, 1.8, 1.8, 1.7], "step": 0.1},
    "ph": {"label": "pH", "avg_key": "ph_avg", "unit": "", "default": [6.3, 6.4, 6.5, 6.4], "step": 0.1},
}

# 1차 데모용 작물별 기준값입니다. 실제 운영 기준에 맞게 조정하세요.
CROP_STANDARDS = {
    "쪽파": {"temperature": (15, 25), "humidity": (60, 75), "co2": (600, 1000), "light": (100, 250), "ec": (1.2, 2.2), "ph": (6.0, 7.0)},
    "부추": {"temperature": (18, 25), "humidity": (60, 75), "co2": (600, 1000), "light": (100, 250), "ec": (1.2, 2.2), "ph": (6.0, 7.0)},
    "유럽상추": {"temperature": (18, 24), "humidity": (60, 75), "co2": (700, 1000), "light": (100, 250), "ec": (1.2, 2.0), "ph": (5.8, 6.5)},
    "허브": {"temperature": (18, 26), "humidity": (55, 75), "co2": (600, 1000), "light": (100, 250), "ec": (1.0, 2.0), "ph": (5.8, 6.8)},
    "화훼": {"temperature": (18, 26), "humidity": (55, 75), "co2": (600, 1000), "light": (100, 250), "ec": (1.0, 2.0), "ph": (5.8, 6.8)},
    "양송이버섯": {"temperature": (16, 20), "humidity": (80, 95), "co2": (600, 1000), "light": (None, None), "ec": (None, None), "ph": (None, None)},
}


def ensure_dirs() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(exist_ok=True)


def _fmt_num(value) -> str:
    try:
        v = float(value)
    except Exception:
        return str(value)
    if pd.isna(v):
        return "-"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.1f}"


def _fmt_value(value, unit: str) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "-"
    suffix = unit or ""
    return f"{_fmt_num(value)}{suffix}"


def _safe_float(value) -> Optional[float]:
    try:
        v = float(value)
        if pd.isna(v):
            return None
        return v
    except Exception:
        return None


def create_default_time_df() -> pd.DataFrame:
    rows = []
    for i, slot in enumerate(TIME_SLOTS):
        row = {"시간": slot}
        for metric_key, meta in METRICS.items():
            row[meta["label"]] = meta["default"][i]
        rows.append(row)
    return pd.DataFrame(rows)


def normalize_time_df(raw_df: pd.DataFrame) -> pd.DataFrame:
    df = raw_df.copy()
    expected_cols = ["시간"] + [m["label"] for m in METRICS.values()]
    for col in expected_cols:
        if col not in df.columns:
            df[col] = ""
    df = df[expected_cols]
    return df


def calculate_env_stats(time_df: pd.DataFrame) -> Dict[str, Dict[str, Optional[float]]]:
    stats: Dict[str, Dict[str, Optional[float]]] = {}
    for metric_key, meta in METRICS.items():
        label = meta["label"]
        values = pd.to_numeric(time_df[label], errors="coerce").dropna()
        if len(values) == 0:
            stats[metric_key] = {"avg": None, "min": None, "max": None}
        else:
            stats[metric_key] = {
                "avg": round(float(values.mean()), 2),
                "min": round(float(values.min()), 2),
                "max": round(float(values.max()), 2),
            }
    return stats


def build_simple_stats(payload: Dict) -> Dict[str, Dict[str, Optional[float]]]:
    stats = {}
    for metric_key, meta in METRICS.items():
        avg = _safe_float(payload.get(meta["avg_key"]))
        stats[metric_key] = {"avg": avg, "min": avg, "max": avg}
    return stats


def judge_metric(avg: Optional[float], min_v: Optional[float], max_v: Optional[float], low: Optional[float], high: Optional[float]) -> Tuple[str, str]:
    if low is None or high is None:
        return "참고", "작물·생육단계별 별도 관리"
    if avg is None:
        return "확인 필요", "측정값 없음"
    if avg < low:
        return "부족", "평균 기준 미만"
    if avg > high:
        return "초과", "평균 기준 초과"
    if (min_v is not None and min_v < low) or (max_v is not None and max_v > high):
        return "주의", "일부 시간대 기준 이탈"
    return "적정", "기준 범위 내"


def get_env_stats(payload: Dict) -> Dict[str, Dict[str, Optional[float]]]:
    if payload.get("env_stats"):
        return payload["env_stats"]
    return build_simple_stats(payload)


def build_environment_rows(payload: Dict) -> List[List[str]]:
    crop = payload.get("crop", "유럽상추")
    standards = CROP_STANDARDS.get(crop, CROP_STANDARDS["유럽상추"])
    stats = get_env_stats(payload)
    rows = []
    for metric_key, meta in METRICS.items():
        low, high = standards.get(metric_key, (None, None))
        unit = meta["unit"]
        avg = stats[metric_key]["avg"]
        min_v = stats[metric_key]["min"]
        max_v = stats[metric_key]["max"]
        status, memo = judge_metric(avg, min_v, max_v, low, high)
        standard = "별도 기준" if low is None or high is None else f"{_fmt_num(low)}~{_fmt_num(high)}{unit}"
        rows.append([
            meta["label"],
            _fmt_value(avg, unit),
            _fmt_value(min_v, unit),
            _fmt_value(max_v, unit),
            standard,
            status,
            memo,
        ])
    return rows


def build_time_rows(payload: Dict) -> List[List[str]]:
    time_rows = payload.get("env_time_rows") or []
    rows = []
    for row in time_rows:
        rows.append([
            row.get("시간", ""),
            _fmt_value(row.get("온도"), "℃"),
            _fmt_value(row.get("습도"), "%"),
            _fmt_value(row.get("CO₂"), "ppm"),
            _fmt_value(row.get("조도"), "μmol/m²/s"),
            _fmt_value(row.get("EC"), ""),
            _fmt_value(row.get("pH"), ""),
        ])
    return rows


def build_work_rows(payload: Dict) -> List[List[str]]:
    selected = set(payload.get("work_items", []))
    rows = []
    for item in WORK_ITEMS:
        note = ""
        if item == "수확" and item in selected:
            note = f"{payload['harvest_quantity']} {payload['harvest_unit']}"
        elif item == "병해충 확인" and item in selected:
            note = "특이사항 입력값 확인"
        elif item in selected:
            note = "수행"
        rows.append([item, "수행" if item in selected else "미수행", note])
    return rows


def build_ai_judgement_rows(payload: Dict) -> List[List[str]]:
    env_rows = build_environment_rows(payload)
    statuses = [r[5] for r in env_rows if r[5] != "참고"]
    serious_count = sum(1 for s in statuses if s in ["부족", "초과", "확인 필요"])
    warning_count = sum(1 for s in statuses if s == "주의")
    if serious_count == 0 and warning_count == 0:
        grade = "양호"
        env_text = "주요 환경지표가 기준 범위 내에서 유지됨"
        action = "동일 조건 유지 및 익일 pH·EC 재확인 권장"
    elif serious_count == 0 and warning_count <= 2:
        grade = "관찰"
        env_text = "평균값은 대체로 안정적이나 일부 시간대 이탈 확인"
        action = "이탈 시간대 원인 확인 및 다음 점검 시 재확인 권장"
    elif serious_count <= 2:
        grade = "주의"
        env_text = "일부 환경지표가 평균 기준 범위를 벗어나 확인 필요"
        action = "기준 이탈 항목 보정 및 다음 점검 시 재확인 권장"
    else:
        grade = "관리 필요"
        env_text = "복수 환경지표에서 기준 이탈이 확인되어 관리 필요"
        action = "환경제어 설정, 양액 상태, 환기 상태 종합 점검 권장"
    abnormal = ", ".join([f"{r[0]} {r[5]}" for r in env_rows if r[5] in ["부족", "초과", "확인 필요", "주의"]]) or "입력값 기준 특이 이상 없음"
    mode_text = "시간대별 입력값의 평균·최저·최고 기준" if payload.get("env_input_mode") == "정밀 입력" else "일일 평균값 기준"
    return [
        ["분석기준", mode_text],
        ["생육환경", env_text],
        ["작업관리", "선택된 작업 항목 기준 수행내역 기록됨"],
        ["이상징후", abnormal],
        ["관리등급", grade],
        ["향후 조치", action],
    ]


def table_to_markdown(headers: List[str], rows: List[List[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    out += ["| " + " | ".join(map(str, row)) + " |" for row in rows]
    return "\n".join(out)


def load_diaries() -> pd.DataFrame:
    columns = [
        "created_at", "diary_date", "farm", "zone", "crop", "worker", "env_input_mode",
        "temperature_avg", "humidity_avg", "co2_avg", "light_avg", "ec_avg", "ph_avg",
        "work_items", "harvest_quantity", "harvest_unit", "memo", "generated_text", "edited_text", "status", "confirmed_by", "pdf_path", "excel_path"
    ]
    if DIARY_CSV.exists():
        return pd.read_csv(DIARY_CSV)
    return pd.DataFrame(columns=columns)


def save_diary(row: Dict) -> None:
    df = load_diaries()
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    df.to_csv(DIARY_CSV, index=False, encoding="utf-8-sig")


def register_korean_font() -> str:
    candidates = [
        "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
        "/Library/Fonts/AppleGothic.ttf",
        "/Library/Fonts/NanumGothic.ttf",
        "/Library/Fonts/NotoSansCJKkr-Regular.otf",
        "/Library/Fonts/NotoSansKR-Regular.otf",
        "C:/Windows/Fonts/malgun.ttf",
        "C:/Windows/Fonts/malgunbd.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "/usr/share/fonts/truetype/nanum/NanumBarunGothic.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJKkr-Regular.otf",
        "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.otf",
    ]
    for font_path in candidates:
        path = Path(font_path)
        if path.exists():
            try:
                pdfmetrics.registerFont(TTFont("KoreanFont", str(path)))
                return "KoreanFont"
            except Exception:
                continue
    try:
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont("HYGothic-Medium"))
        return "HYGothic-Medium"
    except Exception:
        return "Helvetica"


def build_prompt(payload: Dict) -> str:
    env_md = table_to_markdown(["구분", "평균", "최저", "최고", "기준범위", "상태", "비고"], build_environment_rows(payload))
    time_md = ""
    if payload.get("env_input_mode") == "정밀 입력":
        time_md = "\n[시간대별 측정표]\n" + table_to_markdown(["시간", "온도", "습도", "CO₂", "조도", "EC", "pH"], build_time_rows(payload))
    work_md = table_to_markdown(["작업항목", "수행여부", "비고"], build_work_rows(payload))
    judge_md = table_to_markdown(["항목", "AI 판정"], build_ai_judgement_rows(payload))
    return f"""
너는 스마트팜 운영일지 작성 보조자다. 아래 표와 입력값에 근거해서 'AI 종합의견'만 작성하라.

[작성 원칙]
- 확인되지 않은 내용은 쓰지 않는다.
- 병해충 발생은 입력값이 있을 때만 쓴다.
- 평균·최저·최고 및 시간대별 이탈 여부를 반영한다.
- 수치와 표의 판정에 근거해 객관적으로 쓴다.
- 과장된 표현을 쓰지 않는다.
- 문체는 '~함', '~확인됨', '~권장됨' 중심의 공식 문체로 작성한다.
- 5~8문장 이내로 작성한다.

[기본 정보]
- 날짜: {payload['diary_date']}
- 농장명: {payload['farm']}
- 구역: {payload['zone']}
- 작물: {payload['crop']}
- 작업자: {payload['worker']}
- 환경데이터 입력방식: {payload.get('env_input_mode', '간편 입력')}
- 수확량: {payload['harvest_quantity']} {payload['harvest_unit']}
- 특이사항: {payload['memo'] or '없음'}

[재배환경 요약표]
{env_md}
{time_md}

[금일 작업내역표]
{work_md}

[AI 판정표]
{judge_md}

[출력]
AI 종합의견:
""".strip()


def fallback_generate(payload: Dict) -> str:
    judge_rows = build_ai_judgement_rows(payload)
    grade = next((r[1] for r in judge_rows if r[0] == "관리등급"), "확인 필요")
    abnormal = next((r[1] for r in judge_rows if r[0] == "이상징후"), "입력값 기준 특이 이상 없음")
    action = next((r[1] for r in judge_rows if r[0] == "향후 조치"), "다음 점검 시 재확인 권장")
    mode = payload.get("env_input_mode", "간편 입력")
    work_text = ", ".join(payload["work_items"]) if payload["work_items"] else "별도 작업 입력 없음"
    memo = payload["memo"].strip() if payload["memo"] else "특이사항 없음"
    harvest = f"{payload['harvest_quantity']} {payload['harvest_unit']}" if payload["harvest_quantity"] else "수확량 입력 없음"
    if mode == "정밀 입력":
        basis = "09:00, 12:00, 15:00, 18:00 시간대별 측정값을 기준으로 평균·최저·최고값을 산출함"
    else:
        basis = "일일 평균 입력값을 기준으로 환경상태를 검토함"
    return f"""금일 {payload['farm']} {payload['zone']} {payload['crop']} 재배구역의 운영기록을 입력값 기준으로 검토함. {basis}. 주요 환경지표에 대한 종합 관리등급은 '{grade}'로 판정됨. 이상징후는 {abnormal}으로 기록됨. 금일 작업은 {work_text}으로 입력되었으며, 수확량은 {harvest}으로 기록됨. 특이사항은 '{memo}'으로 확인됨. 향후 조치사항으로는 {action}."""


def _get_secret(name: str) -> Optional[str]:
    value = os.getenv(name)
    if value:
        return value
    try:
        return st.secrets.get(name, None)
    except Exception:
        return None


def generate_with_openai(prompt: str) -> Optional[str]:
    api_key = _get_secret("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        response = client.responses.create(model=_get_secret("OPENAI_MODEL") or "gpt-5.5", input=prompt)
        return response.output_text
    except Exception as e:
        st.warning(f"OpenAI API 호출 실패. 기본 템플릿으로 생성합니다: {e}")
        return None


def generate_with_anthropic(prompt: str) -> Optional[str]:
    api_key = _get_secret("ANTHROPIC_API_KEY")
    if not api_key:
        return None
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model=_get_secret("ANTHROPIC_MODEL") or "claude-sonnet-5",
            max_tokens=1800,
            messages=[{"role": "user", "content": prompt}],
        )
        return "\n".join([block.text for block in message.content if getattr(block, "type", "") == "text"])
    except Exception as e:
        st.warning(f"Claude API 호출 실패. 기본 템플릿으로 생성합니다: {e}")
        return None


def generate_diary(payload: Dict, provider: str) -> str:
    prompt = build_prompt(payload)
    if provider == "OpenAI":
        result = generate_with_openai(prompt)
    elif provider == "Claude":
        result = generate_with_anthropic(prompt)
    else:
        result = None
    return result or fallback_generate(payload)


def save_uploaded_files(files, payload: Dict) -> List[Dict]:
    saved = []
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for idx, f in enumerate(files or []):
        safe_name = f"{stamp}_{idx}_{f.name}".replace(" ", "_")
        path = UPLOAD_DIR / safe_name
        with open(path, "wb") as out:
            out.write(f.getbuffer())
        saved.append({
            "diary_date": str(payload["diary_date"]), "farm": payload["farm"], "zone": payload["zone"], "crop": payload["crop"],
            "file_path": str(path), "caption": f"{payload['zone']} {payload['crop']} 작업사진 {idx+1}",
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })
    if saved:
        df_new = pd.DataFrame(saved)
        df = pd.read_csv(PHOTO_CSV) if PHOTO_CSV.exists() else pd.DataFrame()
        df = pd.concat([df, df_new], ignore_index=True)
        df.to_csv(PHOTO_CSV, index=False, encoding="utf-8-sig")
    return saved


def create_pdf(payload: Dict, diary_text: str, photos: List[Dict]) -> Path:
    font_name = register_korean_font()
    filename = f"자동농업일지_{payload['diary_date']}_{payload['farm']}_{payload['zone']}.pdf".replace(" ", "_")
    pdf_path = OUTPUT_DIR / filename

    brand_green = colors.HexColor("#1F7A43")
    brand_dark = colors.HexColor("#14532D")
    brand_soft = colors.HexColor("#EAF5EE")
    line = colors.HexColor("#D9E5DD")
    text_main = colors.HexColor("#1F2933")
    text_sub = colors.HexColor("#6B7280")

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("DocTitle", parent=styles["Title"], fontName=font_name, fontSize=22, leading=27, textColor=brand_dark, alignment=TA_LEFT)
    subtitle_style = ParagraphStyle("DocSub", parent=styles["Normal"], fontName=font_name, fontSize=9.2, leading=13, textColor=text_sub)
    heading_style = ParagraphStyle("DocHeading", parent=styles["Heading2"], fontName=font_name, fontSize=12.5, leading=16, textColor=brand_dark, spaceBefore=4, spaceAfter=6)
    normal_style = ParagraphStyle("DocNormal", parent=styles["Normal"], fontName=font_name, fontSize=9.3, leading=14, textColor=text_main)
    small_style = ParagraphStyle("DocSmall", parent=styles["Normal"], fontName=font_name, fontSize=8.2, leading=11.5, textColor=text_main)
    white_small = ParagraphStyle("WhiteSmall", parent=small_style, fontName=font_name, textColor=colors.white, alignment=1)

    def P(text, style=normal_style):
        safe = escape(str(text)).replace("\n", "<br/>")
        return Paragraph(safe, style)

    def on_page(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setStrokeColor(brand_green)
        canvas.setLineWidth(1.2)
        canvas.line(13*mm, h - 18*mm, w - 13*mm, h - 18*mm)
        canvas.setFont(font_name, 8)
        canvas.setFillColor(text_sub)
        canvas.drawString(13*mm, 9*mm, "자동농업일지 · AI Farm Log")
        canvas.drawCentredString(w/2, 9*mm, "생산기록의 디지털 전환, AI가 함께합니다.")
        canvas.drawRightString(w - 13*mm, 9*mm, f"페이지 {doc.page}")
        canvas.restoreState()

    def section_title(no: str, title: str):
        table = Table(
            [[P(no, white_small), P(title, heading_style)]],
            colWidths=[9*mm, 153*mm],
            style=TableStyle([
                ("BACKGROUND", (0, 0), (0, 0), brand_green),
                ("BOX", (0, 0), (0, 0), 0.25, brand_green),
                ("ALIGN", (0, 0), (0, 0), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 0),
                ("TOPPADDING", (0, 0), (0, 0), 3),
                ("BOTTOMPADDING", (0, 0), (0, 0), 3),
                ("LEFTPADDING", (1, 0), (1, 0), 6),
                ("BOTTOMPADDING", (1, 0), (1, 0), 2),
            ])
        )
        return table

    def make_table(data, col_widths=None, header_rows=0, first_col_header=False):
        converted = [[P(cell, small_style) for cell in row] for row in data]
        table = Table(converted, colWidths=col_widths, repeatRows=header_rows, splitByRow=1)
        style = [
            ("FONTNAME", (0, 0), (-1, -1), font_name),
            ("FONTSIZE", (0, 0), (-1, -1), 8.2),
            ("GRID", (0, 0), (-1, -1), 0.35, line),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]
        if header_rows:
            style += [
                ("BACKGROUND", (0, 0), (-1, header_rows - 1), brand_soft),
                ("TEXTCOLOR", (0, 0), (-1, header_rows - 1), brand_dark),
                ("ALIGN", (0, 0), (-1, header_rows - 1), "CENTER"),
            ]
        if first_col_header:
            style += [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F4FAF6")),
                ("TEXTCOLOR", (0, 0), (0, -1), brand_dark),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
            ]
        table.setStyle(TableStyle(style))
        return table

    def add_split_text_block(story, label: str, text: str):
        # 긴 문장을 표 셀에 넣으면 ReportLab이 페이지를 못 나눠서 터집니다.
        # 라벨만 작은 박스로 두고, 본문은 일반 Paragraph로 흘려보내면 안전합니다.
        label_table = Table(
            [[P(label, small_style)]],
            colWidths=[162*mm],
            style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), brand_soft),
                ("BOX", (0, 0), (-1, -1), 0.35, line),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ])
        )
        story.append(label_table)
        cleaned = str(text or "없음").strip() or "없음"
        paragraphs = [part.strip() for part in cleaned.split("\n") if part.strip()] or ["없음"]
        for part in paragraphs:
            # 너무 긴 한 문단도 잘라서 ReportLab이 한 덩어리로 고집 피우지 못하게 함.
            chunks = [part[i:i+520] for i in range(0, len(part), 520)] or [part]
            for chunk in chunks:
                story.append(P(chunk, normal_style))
                story.append(Spacer(1, 1.8*mm))

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        rightMargin=13*mm,
        leftMargin=13*mm,
        topMargin=20*mm,
        bottomMargin=17*mm,
    )
    story = []

    doc_no = f"AFL-{str(payload['diary_date']).replace('-', '')}-001"

    # 헤더를 중첩 Table 1x2 구조로 만들면 특정 한글 폰트/ReportLab 조합에서 높이를 비정상적으로 크게 계산하는 문제가 생깁니다.
    # 그래서 헤더는 일반 Paragraph + 작은 메타 테이블로 분리합니다. 이것이 훨씬 튼튼합니다.
    story.append(P("자동농업일지", title_style))
    story.append(P("AI Farm Log · AI가 작성한 스마트 농업일지", subtitle_style))
    story.append(Spacer(1, 3*mm))
    meta_data = [
        ["작성일자", str(payload["diary_date"]), "문서번호", doc_no, "문서구분", "PDF 생산기록용"],
    ]
    story.append(make_table(meta_data, [22*mm, 32*mm, 22*mm, 40*mm, 22*mm, 24*mm], first_col_header=True))
    story.append(Spacer(1, 7*mm))

    story.append(section_title("1", "기본 정보"))
    info_data = [
        ["농장명", payload["farm"], "작성자", payload["worker"]],
        ["작물", payload["crop"], "작성일자", str(payload["diary_date"])],
        ["재배구역", payload["zone"], "입력방식", payload.get("env_input_mode", "간편 입력")],
        ["수확량", f"{payload['harvest_quantity']} {payload['harvest_unit']}", "사진증빙", f"{len(photos)}건"],
    ]
    story.append(make_table(info_data, [26*mm, 55*mm, 26*mm, 55*mm], first_col_header=True))
    story.append(Spacer(1, 5*mm))

    story.append(section_title("2", "재배환경 기록"))
    env_stats = get_env_stats(payload)
    env_card_row = []
    for key in ["temperature", "humidity", "co2", "ec", "ph", "light"]:
        meta = METRICS[key]
        stat = env_stats.get(key, {})
        env_card_row.extend([meta["label"], _fmt_value(stat.get("avg"), meta["unit"])])
    story.append(make_table([env_card_row], [13*mm, 14*mm, 13*mm, 14*mm, 13*mm, 14*mm, 13*mm, 14*mm, 13*mm, 14*mm, 13*mm, 14*mm], first_col_header=False))
    story.append(Spacer(1, 3*mm))

    env_data = [["구분", "평균", "최저", "최고", "기준범위", "상태", "비고"]] + build_environment_rows(payload)
    story.append(make_table(env_data, [19*mm, 22*mm, 22*mm, 22*mm, 27*mm, 18*mm, 35*mm], header_rows=1))
    story.append(Spacer(1, 5*mm))

    if payload.get("env_input_mode") == "정밀 입력":
        story.append(section_title("3", "시간대별 측정값"))
        time_data = [["시간", "온도", "습도", "CO₂", "조도", "EC", "pH"]] + build_time_rows(payload)
        story.append(make_table(time_data, [21*mm, 22*mm, 22*mm, 24*mm, 37*mm, 18*mm, 18*mm], header_rows=1))
        story.append(Spacer(1, 5*mm))
        work_no, opinion_no, plan_no = "4", "5", "6"
    else:
        work_no, opinion_no, plan_no = "3", "4", "5"

    story.append(section_title(work_no, "주요 작업내용"))
    work_line = " / ".join(payload["work_items"]) if payload["work_items"] else "별도 작업 입력 없음"
    story.append(make_table([["작업내용", work_line]], [30*mm, 132*mm], first_col_header=True))
    story.append(Spacer(1, 2*mm))
    add_split_text_block(story, "특이사항/메모", payload["memo"] or "없음")
    story.append(Spacer(1, 5*mm))

    story.append(section_title(opinion_no, "AI 작성 일지"))
    add_split_text_block(story, "AI 작성문", diary_text or "AI 작성 일지 없음")
    story.append(Spacer(1, 3*mm))

    judge_rows = build_ai_judgement_rows(payload)
    summary_text = "\n".join([f"- {r[0]}: {r[1]}" for r in judge_rows])
    add_split_text_block(story, "AI 요약", summary_text)
    story.append(Spacer(1, 5*mm))

    action = next((r[1] for r in judge_rows if r[0] == "향후 조치"), "다음 점검 시 재확인 권장")
    story.append(section_title(plan_no, "다음 계획"))
    story.append(make_table([["생성일시", datetime.now().strftime("%Y-%m-%d %H:%M")]], [30*mm, 132*mm], first_col_header=True))
    story.append(Spacer(1, 2*mm))
    add_split_text_block(story, "점검계획", action)

    if photos:
        story.append(PageBreak())
        story.append(section_title("첨부", "작업 사진대지"))
        story.append(Spacer(1, 4*mm))
        for p in photos:
            path = Path(p["file_path"])
            if path.exists():
                story.append(P(p.get("caption", path.name), small_style))
                try:
                    img = RLImage(str(path))
                    max_w, max_h = 150*mm, 90*mm
                    ratio = min(max_w / img.imageWidth, max_h / img.imageHeight)
                    img.drawWidth = img.imageWidth * ratio
                    img.drawHeight = img.imageHeight * ratio
                    story.append(img)
                except Exception:
                    story.append(P(f"이미지 삽입 실패: {path.name}", small_style))
                story.append(Spacer(1, 5*mm))

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return pdf_path

def create_excel(payload: Dict, diary_text: str) -> Path:
    filename = f"AI운영일지_{payload['diary_date']}_{payload['farm']}_{payload['zone']}.xlsx".replace(" ", "_")
    excel_path = OUTPUT_DIR / filename
    summary_df = pd.DataFrame([{
        "작성일자": payload["diary_date"], "농장": payload["farm"], "구역": payload["zone"], "작물": payload["crop"], "작업자": payload["worker"],
        "환경데이터 입력방식": payload.get("env_input_mode", "간편 입력"), "수확량": payload["harvest_quantity"], "단위": payload["harvest_unit"],
        "특이사항": payload["memo"], "AI 종합의견": diary_text,
    }])
    env_df = pd.DataFrame(build_environment_rows(payload), columns=["구분", "평균", "최저", "최고", "기준범위", "상태", "비고"])
    time_df = pd.DataFrame(build_time_rows(payload), columns=["시간", "온도", "습도", "CO₂", "조도", "EC", "pH"])
    work_df = pd.DataFrame(build_work_rows(payload), columns=["작업항목", "수행여부", "비고"])
    judge_df = pd.DataFrame(build_ai_judgement_rows(payload), columns=["항목", "AI 판정"])
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="기본정보")
        env_df.to_excel(writer, index=False, sheet_name="환경요약")
        if payload.get("env_input_mode") == "정밀 입력":
            time_df.to_excel(writer, index=False, sheet_name="시간대별측정")
        work_df.to_excel(writer, index=False, sheet_name="작업내역")
        judge_df.to_excel(writer, index=False, sheet_name="AI판정")
    return excel_path



def inject_brand_css() -> None:
    """Streamlit 기본 화면을 자동농업일지 데모 서비스처럼 보이게 보정합니다."""
    st.markdown(
        """
        <style>
        :root {
            --brand-green: #1F7A43;
            --brand-dark: #14532D;
            --brand-soft: #EAF5EE;
            --page-bg: #F8FAF7;
            --text-main: #1F2933;
            --text-sub: #6B7280;
            --line: #D9E5DD;
        }

        .stApp {
            background: linear-gradient(180deg, #F8FAF7 0%, #FFFFFF 42%);
            color: var(--text-main);
        }

        div.block-container {
            padding-top: 1.1rem;
            padding-bottom: 3rem;
            max-width: 1320px;
        }

        header[data-testid="stHeader"] {
            background: rgba(248, 250, 247, 0.82);
            backdrop-filter: blur(8px);
        }

        section[data-testid="stSidebar"] {
            background: #FFFFFF;
            border-right: 1px solid var(--line);
        }

        .brand-nav {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0.4rem 0 1.1rem 0;
            border-bottom: 1px solid rgba(217, 229, 221, .75);
            margin-bottom: 1.25rem;
        }
        .brand-logo {
            display: flex;
            align-items: center;
            gap: .55rem;
            font-weight: 850;
            color: var(--brand-dark);
            font-size: 1.28rem;
            letter-spacing: -0.04em;
        }
        .leaf-mark {
            width: 30px;
            height: 30px;
            border-radius: 9px;
            background: linear-gradient(135deg, #2F855A, #14532D);
            display: inline-flex;
            align-items: center;
            justify-content: center;
            color: #fff;
            font-size: 17px;
        }
        .brand-menu {
            display: flex;
            gap: 1.15rem;
            align-items: center;
            color: #374151;
            font-size: .94rem;
        }
        .brand-chip {
            border: 1px solid var(--brand-green);
            color: var(--brand-green);
            border-radius: 999px;
            padding: .38rem .8rem;
            font-weight: 700;
            background: #fff;
        }

        .hero {
            position: relative;
            overflow: hidden;
            border: 1px solid rgba(217, 229, 221, .95);
            border-radius: 28px;
            background:
                radial-gradient(circle at 88% 20%, rgba(47, 133, 90, .12), transparent 30%),
                linear-gradient(135deg, #FFFFFF 0%, #F2FAF4 64%, #E9F5EE 100%);
            padding: 2.1rem 2.2rem;
            box-shadow: 0 18px 42px rgba(20, 83, 45, .08);
            margin-bottom: 1.35rem;
        }
        .hero-grid {
            display: grid;
            grid-template-columns: 1.15fr .85fr;
            gap: 1.3rem;
            align-items: center;
        }
        .hero h1 {
            font-size: 2.55rem;
            line-height: 1.18;
            letter-spacing: -0.07em;
            margin: 0 0 .9rem 0;
            color: #111827;
        }
        .hero h1 strong {
            color: var(--brand-green);
        }
        .hero p {
            margin: 0 0 1.15rem 0;
            color: #4B5563;
            font-size: 1.05rem;
            line-height: 1.78;
        }
        .hero-badges {
            display: flex;
            gap: .55rem;
            flex-wrap: wrap;
            margin-top: 1rem;
        }
        .hero-badge {
            background: #fff;
            border: 1px solid var(--line);
            color: #14532D;
            border-radius: 999px;
            padding: .45rem .74rem;
            font-size: .9rem;
            font-weight: 700;
        }
        .pdf-mock {
            background: rgba(255,255,255,.92);
            border: 1px solid var(--line);
            border-radius: 18px;
            padding: 1rem;
            box-shadow: 0 18px 38px rgba(20, 83, 45, .12);
        }
        .pdf-mock-title {
            color: var(--brand-dark);
            font-weight: 850;
            padding-bottom: .65rem;
            border-bottom: 2px solid var(--brand-green);
            margin-bottom: .7rem;
        }
        .mock-row {
            display: flex;
            justify-content: space-between;
            border-bottom: 1px solid #E5E7EB;
            padding: .46rem 0;
            font-size: .88rem;
        }
        .mock-label { color: #6B7280; }
        .mock-value { font-weight: 700; color: #111827; }
        .mock-pill {
            margin-top: .8rem;
            background: var(--brand-green);
            color: #fff;
            border-radius: 999px;
            padding: .55rem .7rem;
            text-align: center;
            font-weight: 850;
        }

        .section-label {
            font-size: .85rem;
            color: var(--brand-green);
            font-weight: 850;
            letter-spacing: -0.02em;
            margin: .2rem 0 .5rem 0;
        }

        div[data-testid="stVerticalBlock"] > div:has(.input-card-marker),
        div[data-testid="stVerticalBlock"] > div:has(.result-card-marker) {
            border: 1px solid var(--line);
            background: #FFFFFF;
            border-radius: 22px;
            padding: 1.15rem 1.25rem 1.25rem 1.25rem;
            box-shadow: 0 14px 34px rgba(17, 24, 39, .05);
        }

        .card-title {
            display: flex;
            align-items: center;
            gap: .55rem;
            font-size: 1.18rem;
            font-weight: 850;
            color: #111827;
            letter-spacing: -0.04em;
            margin-bottom: .15rem;
        }
        .card-desc {
            color: #6B7280;
            font-size: .93rem;
            margin-bottom: .75rem;
        }

        .result-box {
            border: 1px solid #D9E5DD;
            border-radius: 16px;
            background: #FFFFFF;
            padding: 1rem 1.05rem;
            line-height: 1.75;
            font-size: .98rem;
            min-height: 260px;
            white-space: pre-wrap;
        }

        .success-panel {
            border: 1px solid #B7DEC5;
            background: #F0FAF3;
            border-radius: 16px;
            padding: .85rem 1rem;
            color: #14532D;
            font-weight: 750;
            margin-bottom: .85rem;
        }

        div.stButton > button[kind="primary"], div.stDownloadButton > button {
            background: linear-gradient(135deg, #1F7A43, #14532D) !important;
            color: white !important;
            border: 0 !important;
            border-radius: 12px !important;
            padding: .72rem 1rem !important;
            font-weight: 850 !important;
            box-shadow: 0 10px 22px rgba(31, 122, 67, .22);
        }

        div.stButton > button:not([kind="primary"]) {
            border-radius: 12px !important;
            border: 1px solid #BFD8C8 !important;
            color: #14532D !important;
            font-weight: 750 !important;
        }

        [data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid var(--line);
            border-radius: 16px;
            padding: .8rem .85rem;
        }

        .small-muted {
            color: #6B7280;
            font-size: .85rem;
        }

        @media (max-width: 900px) {
            .brand-menu { display: none; }
            .hero-grid { grid-template-columns: 1fr; }
            .hero h1 { font-size: 2rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

def init_state() -> None:
    defaults = {"generated_text": "", "last_payload": None, "last_photos": [], "time_df": create_default_time_df()}
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def main() -> None:
    st.set_page_config(page_title="자동농업일지", page_icon="🌱", layout="wide")
    ensure_dirs()
    init_state()
    inject_brand_css()

    st.markdown(
        """
        <div class="brand-nav">
            <div class="brand-logo"><span class="leaf-mark">✓</span><span>자동농업일지</span></div>
            <div class="brand-menu">
                <span>서비스 소개</span>
                <span>기능</span>
                <span>샘플 PDF</span>
                <span>요금안내</span>
                <span class="brand-chip">데모버전</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="hero">
            <div class="hero-grid">
                <div>
                    <h1>농업일지,<br><strong>입력만 하면 PDF로 완성</strong></h1>
                    <p>작물·재배환경·작업내용을 입력하면 AI가 보기 좋은 농업일지를 자동으로 작성합니다.<br>
                    스마트팜 운영기록, 보조사업 증빙, 내부 보고용 문서까지 한 번에 정리하세요.</p>
                    <div class="hero-badges">
                        <span class="hero-badge">간편 입력</span>
                        <span class="hero-badge">AI 자동 작성</span>
                        <span class="hero-badge">PDF 저장</span>
                        <span class="hero-badge">환경데이터 판정</span>
                    </div>
                </div>
                <div class="pdf-mock">
                    <div class="pdf-mock-title">오늘의 농업일지 미리보기</div>
                    <div class="mock-row"><span class="mock-label">작물</span><span class="mock-value">상추</span></div>
                    <div class="mock-row"><span class="mock-label">재배구역</span><span class="mock-value">A동 / 1단 재배대</span></div>
                    <div class="mock-row"><span class="mock-label">온도</span><span class="mock-value">23.8℃</span></div>
                    <div class="mock-row"><span class="mock-label">습도</span><span class="mock-value">61%</span></div>
                    <div class="mock-row"><span class="mock-label">CO₂</span><span class="mock-value">720ppm</span></div>
                    <div class="mock-pill">PDF 다운로드 준비</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.markdown("### 설정")
        provider = st.selectbox("AI 생성 방식", ["기본 템플릿", "OpenAI", "Claude"])
        st.caption("API 키가 없으면 기본 템플릿으로 작동합니다.")
        st.divider()
        st.markdown("### 저장된 일지")
        df = load_diaries()
        st.metric("총 저장 건수", len(df))
        if not df.empty:
            cols = [c for c in ["diary_date", "farm", "zone", "crop", "env_input_mode", "status"] if c in df.columns]
            st.dataframe(df[cols].tail(8), use_container_width=True, hide_index=True)

    left, right = st.columns([1.05, 1.0], gap="large")

    with left:
        st.markdown('<span class="input-card-marker"></span>', unsafe_allow_html=True)
        st.markdown('<div class="card-title">새 농업일지 작성</div><div class="card-desc">기본 정보와 재배환경, 작업내용을 입력하세요.</div>', unsafe_allow_html=True)

        diary_date = st.date_input("작성일자", value=date.today())
        c1, c2 = st.columns(2)
        with c1:
            farm = st.selectbox("농장명", DEFAULT_FARMS)
            crop = st.selectbox("작물", DEFAULT_CROPS, index=2 if "유럽상추" in DEFAULT_CROPS else 0)
            worker = st.text_input("작성자", value="고기봉")
        with c2:
            zone = st.selectbox("재배구역", DEFAULT_ZONES)
            harvest_quantity = st.number_input("수확량", min_value=0.0, value=0.0, step=0.1)
            harvest_unit = st.selectbox("수확 단위", ["kg", "g", "개", "box"])

        st.markdown('<div class="section-label">재배환경 데이터</div>', unsafe_allow_html=True)
        env_input_mode = st.radio("입력 방식", ["간편 입력", "정밀 입력"], horizontal=True, help="정밀 입력은 09·12·15·18시 값을 입력하면 평균·최저·최고를 자동 계산합니다.")

        payload_base = {"diary_date": str(diary_date), "farm": farm, "zone": zone, "crop": crop, "worker": worker}

        if env_input_mode == "정밀 입력":
            st.caption("시간대별 환경값을 입력하면 평균·최저·최고가 자동 계산됩니다.")
            edited_time_df = st.data_editor(
                st.session_state.time_df,
                num_rows="fixed",
                use_container_width=True,
                key="env_time_editor",
                disabled=["시간"],
            )
            st.session_state.time_df = normalize_time_df(edited_time_df)
            env_stats = calculate_env_stats(st.session_state.time_df)
            env_time_rows = st.session_state.time_df.to_dict("records")
            simple_values = {meta["avg_key"]: env_stats[key]["avg"] for key, meta in METRICS.items()}
        else:
            s1, s2, s3 = st.columns(3)
            with s1:
                temperature_avg = st.number_input("온도(℃)", value=23.8, step=0.1)
                humidity_avg = st.number_input("습도(%)", value=61.0, step=0.1)
            with s2:
                co2_avg = st.number_input("CO₂(ppm)", value=720.0, step=1.0)
                light_avg = st.number_input("조도(μmol/m²/s)", value=180.0, step=1.0)
            with s3:
                ec_avg = st.number_input("EC", value=1.6, step=0.1)
                ph_avg = st.number_input("pH", value=6.2, step=0.1)
            simple_values = {
                "temperature_avg": temperature_avg, "humidity_avg": humidity_avg, "co2_avg": co2_avg,
                "light_avg": light_avg, "ec_avg": ec_avg, "ph_avg": ph_avg,
            }
            temp_payload = {**payload_base, **simple_values}
            env_stats = build_simple_stats(temp_payload)
            env_time_rows = []

        st.markdown('<div class="section-label">작업 내용</div>', unsafe_allow_html=True)
        work_items = st.multiselect(
            "수행 작업",
            WORK_ITEMS,
            default=["관수", "양액 보충", "EC 점검", "병해충 확인"],
        )
        memo = st.text_area(
            "특이사항/메모",
            value="오늘 상추 생육 상태는 전반적으로 양호했으며, 일부 잎 끝 마름 증상이 관찰되어 다음 점검 시 확인 예정입니다.",
            height=110,
        )
        uploaded_files = st.file_uploader("작업 사진 업로드", type=["png", "jpg", "jpeg"], accept_multiple_files=True)

        payload = {
            **payload_base,
            **simple_values,
            "env_input_mode": env_input_mode,
            "env_stats": env_stats,
            "env_time_rows": env_time_rows,
            "work_items": work_items,
            "harvest_quantity": harvest_quantity,
            "harvest_unit": harvest_unit,
            "memo": memo,
        }

        with st.expander("환경 데이터 판정 미리보기", expanded=False):
            env_preview = pd.DataFrame(build_environment_rows(payload), columns=["구분", "평균", "최저", "최고", "기준범위", "상태", "비고"])
            st.dataframe(env_preview, use_container_width=True, hide_index=True)
            if env_input_mode == "정밀 입력":
                st.dataframe(pd.DataFrame(build_time_rows(payload), columns=["시간", "온도", "습도", "CO₂", "조도", "EC", "pH"]), use_container_width=True, hide_index=True)

        if st.button("AI 농업일지 생성하기", type="primary", use_container_width=True):
            photos = save_uploaded_files(uploaded_files, payload)
            st.session_state.generated_text = generate_diary(payload, provider)
            st.session_state.last_payload = payload
            st.session_state.last_photos = photos
            st.toast("AI 농업일지 초안이 생성되었습니다.", icon="✅")

    with right:
        st.markdown('<span class="result-card-marker"></span>', unsafe_allow_html=True)
        st.markdown('<div class="card-title">AI 작성 결과</div><div class="card-desc">생성된 문장을 검토하고 PDF로 저장하세요.</div>', unsafe_allow_html=True)

        if st.session_state.generated_text:
            st.markdown('<div class="success-panel">AI 작성이 완료되었습니다. 내용을 확인하고 PDF로 다운로드하세요.</div>', unsafe_allow_html=True)
        else:
            st.info("왼쪽 입력값을 확인한 뒤 AI 농업일지를 생성하세요.")

        edited_text = st.text_area("AI 작성 일지", value=st.session_state.generated_text, height=330, label_visibility="collapsed")

        c1, c2 = st.columns(2)
        with c1:
            status = st.selectbox("문서 상태", ["초안", "확정"])
        with c2:
            confirmed_by = st.text_input("확정자", value="고기봉")

        if st.button("PDF/Excel 생성", use_container_width=True):
            if not st.session_state.last_payload:
                st.error("먼저 AI 농업일지를 생성하세요.")
            else:
                current_payload = st.session_state.last_payload
                pdf_path = create_pdf(current_payload, edited_text, st.session_state.last_photos)
                excel_path = create_excel(current_payload, edited_text)
                save_row = {**current_payload}
                save_row.pop("env_stats", None)
                save_row.pop("env_time_rows", None)
                save_row.update({
                    "work_items": ", ".join(current_payload["work_items"]),
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                    "generated_text": st.session_state.generated_text,
                    "edited_text": edited_text,
                    "status": status,
                    "confirmed_by": confirmed_by,
                    "pdf_path": str(pdf_path),
                    "excel_path": str(excel_path),
                })
                save_diary(save_row)
                st.session_state.latest_pdf_path = str(pdf_path)
                st.session_state.latest_excel_path = str(excel_path)
                st.success("출력 파일 생성 완료")

        if st.session_state.get("latest_pdf_path"):
            pdf_path = Path(st.session_state.latest_pdf_path)
            if pdf_path.exists():
                with open(pdf_path, "rb") as f:
                    st.download_button("PDF 다운로드", f, file_name=pdf_path.name, mime="application/pdf", use_container_width=True)
        if st.session_state.get("latest_excel_path"):
            excel_path = Path(st.session_state.latest_excel_path)
            if excel_path.exists():
                with open(excel_path, "rb") as f:
                    st.download_button("Excel 다운로드", f, file_name=excel_path.name, mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)

        st.markdown("#### 최근 저장 데이터")
        df2 = load_diaries()
        if df2.empty:
            st.caption("아직 저장된 일지가 없습니다.")
        else:
            cols = [c for c in ["diary_date", "farm", "zone", "crop", "status", "created_at"] if c in df2.columns]
            st.dataframe(df2[cols].tail(8), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
