# 팜로그AI 데모 - 시간대별 환경데이터 버전

PC에서 실행하는 Streamlit 기반 AI 농업일지 자동작성 MVP입니다.

## 주요 기능

- 간편 입력: 일일 평균값 직접 입력
- 정밀 입력: 09:00 / 12:00 / 15:00 / 18:00 시간대별 환경값 입력
- 시간대별 입력값 기준 평균·최저·최고 자동 계산
- 작물별 기준값과 비교하여 적정/주의/부족/초과 자동 판정
- AI 종합의견 생성
- 표/항목형 PDF 운영일지 출력
- Excel 원본/판정 데이터 출력
- 작업 사진대지 PDF 포함
- API 키가 없어도 기본 템플릿 방식으로 동작

## 실행 방법, Mac

```bash
cd ~/Downloads
unzip farmlog_ai_demo_timeslots.zip -d farmlog_ai_demo_timeslots
cd farmlog_ai_demo_timeslots/farmlog_ai_demo
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## 실행 방법, Windows PowerShell

```powershell
cd $HOME\Downloads
Expand-Archive .\farmlog_ai_demo_timeslots.zip -DestinationPath .\farmlog_ai_demo_timeslots
cd .\farmlog_ai_demo_timeslots\farmlog_ai_demo
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## API 키 설정, 선택사항

API 키가 없으면 기본 템플릿으로 일지가 생성됩니다.

환경변수로 설정할 수 있습니다.

```bash
export OPENAI_API_KEY="sk-..."
export ANTHROPIC_API_KEY="sk-ant-..."
streamlit run app.py
```

또는 `.streamlit/secrets.toml.example` 파일을 `.streamlit/secrets.toml`로 복사해 키를 입력하세요.

## 작물별 기준값 수정

`app.py` 상단의 `CROP_STANDARDS` 값을 수정하면 됩니다.

예시:

```python
"유럽상추": {
    "temperature": (18, 24),
    "humidity": (60, 75),
    "co2": (700, 1000),
    "light": (100, 250),
    "ec": (1.2, 2.0),
    "ph": (5.8, 6.5),
}
```

## 추천 사용 방식

외부 시연이나 제안용으로는 `정밀 입력`을 보여주는 것이 좋습니다.  
시간대별 측정값 → 평균·최저·최고 자동 산출 → 기준값 비교 → AI 종합판정 → PDF 출력 흐름이 보여서 단순 글쓰기 툴보다 설득력이 높습니다.
