import sqlite3
import hashlib
from datetime import datetime, timezone, timedelta
import pandas as pd
import requests
import streamlit as st

# ==========================================
# 0. 기본 설정 & 디자인
# ==========================================
st.set_page_config(
    page_title="EPL 빅6 승부예측 대시보드", page_icon="⚽", layout="wide"
)

st.title("⚽ EPL 빅6 승부예측 챌린지")

# API Key 보안 설정 (로컬 실행 및 Streamlit Cloud 배포 모두 지원)
try:
    FOOTBALL_API_KEY = st.secrets.get("FOOTBALL_API_KEY", "6618b2c416e0450dbd20cd9fd2245144")
    ODDS_API_KEY = st.secrets.get("ODDS_API_KEY", "")
except Exception:
    FOOTBALL_API_KEY = "6618b2c416e0450dbd20cd9fd2245144"
    ODDS_API_KEY = ""

# 세션 상태 내 현재 선택된 메뉴 관리
if "nav_choice" not in st.session_state:
    st.session_state["nav_choice"] = "🔮 경기 예측"

# 세션 상태 내 로그인 유저 정보 관리
if "logged_in_user" not in st.session_state:
    st.session_state["logged_in_user"] = None

# ==========================================
# EPL 및 주요 팀명 한글 매핑 & 로고 사전
# ==========================================
TEAM_NAME_KOR = {
    "Arsenal FC": "아스날",
    "Chelsea FC": "첼시",
    "Liverpool FC": "리버풀",
    "Manchester City FC": "맨체스터 시티",
    "Manchester United FC": "맨체스터 유나이티드",
    "Tottenham Hotspur FC": "토트넘 핫스퍼",
    "Coventry City FC": "코벤트리 시티",
    "Sunderland AFC": "선덜랜드",
    "Hull City AFC": "헐 시티",
    "Leeds United FC": "리즈 유나이티드",
    "Aston Villa FC": "아스톤 빌라",
    "Newcastle United FC": "뉴캐슬",
    "West Ham United FC": "웨스트햄",
    "Brighton & Hove Albion FC": "브라이튼",
    "Wolverhampton Wanderers FC": "울버햄튼",
    "Fulham FC": "풀럼",
    "AFC Bournemouth": "본머스",
    "Crystal Palace FC": "크리스탈 팰리스",
    "Brentford FC": "브렌트포드",
    "Everton FC": "에버턴",
    "Nottingham Forest FC": "노팅엄 포레스트",
    "Leicester City FC": "레스터 시티",
    "Ipswich Town FC": "입스위치 타운",
    "Southampton FC": "사우샘프턴",
}

TEAM_LOGOS = {
    "아스날": "https://crests.football-data.org/57.png",
    "첼시": "https://crests.football-data.org/61.png",
    "리버풀": "https://crests.football-data.org/64.png",
    "맨체스터 시티": "https://crests.football-data.org/65.png",
    "맨체스터 유나이티드": "https://crests.football-data.org/66.png",
    "토트넘 핫스퍼": "https://crests.football-data.org/73.png",
    "뉴캐슬": "https://crests.football-data.org/67.png",
    "풀럼": "https://crests.football-data.org/63.png",
    "아스톤 빌라": "https://crests.football-data.org/58.png",
    "웨스트햄": "https://crests.football-data.org/563.png",
    "울버햄튼": "https://crests.football-data.org/76.png",
    "에버턴": "https://crests.football-data.org/62.png",
    "브라이튼": "https://crests.football-data.org/397.png",
    "크리스탈 팰리스": "https://crests.football-data.org/354.png",
    "브렌트포드": "https://crests.football-data.org/402.png",
    "본머스": "https://crests.football-data.org/1044.png",
    "노팅엄 포레스트": "https://crests.football-data.org/351.png",
    "레스터 시티": "https://crests.football-data.org/338.png",
    "입스위치 타운": "https://crests.football-data.org/349.png",
    "사우샘프턴": "https://crests.football-data.org/340.png",
}

BIG6_TEAMS_KOR = [
    "아스날",
    "첼시",
    "리버풀",
    "맨체스터 시티",
    "맨체스터 유나이티드",
    "토트넘 핫스퍼",
]


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def get_kor_name(eng_name):
    return TEAM_NAME_KOR.get(eng_name, eng_name)


def get_team_logo(team_kor, match_crest=None):
    if team_kor in TEAM_LOGOS:
        return TEAM_LOGOS[team_kor]
    if match_crest:
        return match_crest
    return "https://crests.football-data.org/PL.png"


def is_big6_match(home_kor, away_kor):
    return (home_kor in BIG6_TEAMS_KOR) or (away_kor in BIG6_TEAMS_KOR)


def convert_to_kst(utc_date_str):
    if not utc_date_str:
        return "시간 미정"
    try:
        utc_dt = datetime.fromisoformat(utc_date_str.replace("Z", "+00:00"))
        kst_tz = timezone(timedelta(hours=9))
        kst_dt = utc_dt.astimezone(kst_tz)
        return kst_dt.strftime("%m월 %d일 %H:%M")
    except Exception:
        return utc_date_str


def is_match_locked(utc_date_str):
    if not utc_date_str:
        return False
    try:
        utc_dt = datetime.fromisoformat(utc_date_str.replace("Z", "+00:00"))
        now_utc = datetime.now(timezone.utc)
        lock_time = utc_dt - timedelta(minutes=10)
        return now_utc >= lock_time
    except Exception:
        return False


# ==========================================
# 1. DB 초기화 및 '축구왕' 데이터 삭제 처리
# ==========================================
conn = sqlite3.connect("epl_predictions_v3.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute(
    """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    password TEXT NOT NULL,
    nickname TEXT NOT NULL,
    email TEXT,
    favorite_team TEXT NOT NULL
)
"""
)

cursor.execute(
    """
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_name TEXT,
    match_id TEXT,
    match_round INTEGER,
    home_team TEXT,
    away_team TEXT,
    pred_home INTEGER,
    pred_away INTEGER,
    pred_winner TEXT,
    odds REAL,
    actual_home INTEGER,
    actual_away INTEGER,
    status TEXT DEFAULT 'SCHEDULED',
    earned_score INTEGER DEFAULT 0,
    UNIQUE(user_name, match_id) ON CONFLICT REPLACE
)
"""
)

cursor.execute(
    """
CREATE TABLE IF NOT EXISTS round_bonus (
    user_name TEXT,
    match_round INTEGER,
    bonus_score INTEGER DEFAULT 0,
    UNIQUE(user_name, match_round) ON CONFLICT REPLACE
)
"""
)
conn.commit()

cursor.execute("DELETE FROM users WHERE nickname = '축구왕' OR username = '축구왕'")
cursor.execute("DELETE FROM predictions WHERE user_name = '축구왕'")
cursor.execute("DELETE FROM round_bonus WHERE user_name = '축구왕'")
conn.commit()


# ==========================================
# 2. API 데이터 가져오기
# ==========================================
@st.cache_data(ttl=1800)
def fetch_epl_matches(api_key):
    if not api_key:
        return []
    url = "https://api.football-data.org/v4/competitions/PL/matches"
    headers = {"X-Auth-Token": api_key}
    try:
        res = requests.get(url, headers=headers, timeout=5)
        if res.status_code == 200:
            return res.json().get("matches", [])
    except Exception:
        pass
    return []


@st.cache_data(ttl=3600)
def fetch_odds_data(api_key):
    if not api_key:
        return {}
    url = f"https://api.the-odds-api.com/v4/sports/soccer_epl/odds/?apiKey={api_key}&regions=uk&markets=h2h"
    try:
        res = requests.get(url, timeout=5)
        if res.status_code == 200:
            data = res.json()
            odds_map = {}
            for match in data:
                home, away = match["home_team"], match["away_team"]
                outcomes = match["bookmakers"][0]["markets"][0]["outcomes"]
                odds_map[f"{home} vs {away}"] = {
                    "home": next(
                        (o["price"] for o in outcomes if o["name"] == home), 1.9
                    ),
                    "away": next(
                        (o["price"] for o in outcomes if o["name"] == away), 3.5
                    ),
                    "draw": next(
                        (o["price"] for o in outcomes if o["name"] == "Draw"),
                        3.2,
                    ),
                }
            return odds_map
    except Exception:
        pass
    return {}


raw_matches = fetch_epl_matches(FOOTBALL_API_KEY)
odds_data = fetch_odds_data(ODDS_API_KEY)

if not raw_matches:
    raw_matches = [
        {
            "id": 2001,
            "matchday": 1,
            "utcDate": "2026-08-22T14:00:00Z",
            "status": "FINISHED",
            "homeTeam": {"name": "Arsenal FC", "crest": "https://crests.football-data.org/57.png"},
            "awayTeam": {"name": "Chelsea FC", "crest": "https://crests.football-data.org/61.png"},
            "score": {"fullTime": {"home": 2, "away": 1}},
        }
    ]

# ==========================================
# 3. 사이드바 사용자 로그인 / 회원가입 기능
# ==========================================
st.sidebar.header("👤 사용자 정보")

if st.session_state["logged_in_user"]:
    curr_user = st.session_state["logged_in_user"]
    user_name = curr_user["nickname"]
    st.sidebar.success(f"🔑 **{user_name}**님 환영합니다!")
    st.sidebar.caption(f"❤️ 좋아하는 팀: {curr_user['favorite_team']}")
    if st.sidebar.button("로그아웃", use_container_width=True):
        st.session_state["logged_in_user"] = None
        st.rerun()
else:
    auth_tab1, auth_tab2 = st.sidebar.tabs(["로그인", "회원가입"])

    with auth_tab1:
        login_id = st.text_input("아이디", key="login_id")
        login_pw = st.text_input("비밀번호", type="password", key="login_pw")
        if st.button("로그인", use_container_width=True, type="primary"):
            if login_id and login_pw:
                hashed_pw = hash_password(login_pw)
                cursor.execute(
                    "SELECT username, nickname, email, favorite_team FROM users WHERE username = ? AND password = ?",
                    (login_id, hashed_pw),
                )
                u_res = cursor.fetchone()
                if u_res:
                    st.session_state["logged_in_user"] = {
                        "username": u_res[0],
                        "nickname": u_res[1],
                        "email": u_res[2],
                        "favorite_team": u_res[3],
                    }
                    st.success("로그인 성공!")
                    st.rerun()
                else:
                    st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
            else:
                st.warning("아이디와 비밀번호를 모두 입력해주세요.")

    with auth_tab2:
        reg_id = st.text_input("아이디 *", key="reg_id")
        reg_pw = st.text_input("비밀번호 *", type="password", key="reg_pw")
        reg_nickname = st.text_input("닉네임 *", key="reg_nickname")
        reg_email = st.text_input("이메일 (선택)", key="reg_email")
        team_options = BIG6_TEAMS_KOR + ["기타"]
        reg_fav_team = st.selectbox("좋아하는 팀 *", team_options, key="reg_fav_team")

        if st.button("회원가입", use_container_width=True):
            if reg_id and reg_pw and reg_nickname and reg_fav_team:
                cursor.execute("SELECT username FROM users WHERE username = ?", (reg_id,))
                if cursor.fetchone():
                    st.error("이미 존재하는 아이디입니다.")
                else:
                    cursor.execute(
                        "INSERT INTO users (username, password, nickname, email, favorite_team) VALUES (?, ?, ?, ?, ?)",
                        (reg_id, hash_password(reg_pw), reg_nickname, reg_email if reg_email else "", reg_fav_team),
                    )
                    conn.commit()
                    st.success("회원가입이 완료되었습니다! 로그인해 주세요.")
            else:
                st.warning("필수 필드를 모두 입력해주세요.")

    user_name = "비회원"

st.sidebar.divider()

menu_list = [
    "🔮 경기 예측",
    "📊 마이 리포트",
    "🏆 통합 순위표",
    "⚽ 팀별 분석",
]

for menu in menu_list:
    is_active = st.session_state["nav_choice"] == menu
    btn_type = "primary" if is_active else "secondary"
    if st.sidebar.button(menu, key=f"nav_{menu}", use_container_width=True, type=btn_type):
        st.session_state["nav_choice"] = menu
        st.rerun()

nav_choice = st.session_state["nav_choice"]

# ==========================================
# 4. 점수 정산 및 전체 유저 통계 집계 로직
# ==========================================
all_preds_df = pd.read_sql_query("SELECT * FROM predictions", conn)

if not all_preds_df.empty:
    for idx, row in all_preds_df.iterrows():
        m_id = str(row["match_id"])
        u_name = row["user_name"]
        m_info = next((m for m in raw_matches if str(m["id"]) == m_id), None)

        if m_info and m_info["status"] == "FINISHED":
            act_h = m_info["score"]["fullTime"]["home"]
            act_a = m_info["score"]["fullTime"]["away"]

            if act_h is not None and act_a is not None:
                act_winner = (
                    "HOME"
                    if act_h > act_a
                    else ("AWAY" if act_a > act_h else "DRAW")
                )

                earned = 0
                if row["pred_winner"] == act_winner:
                    earned += 1
                    if (
                        row["pred_home"] == act_h
                        and row["pred_away"] == act_a
                    ):
                        earned += 4

                cursor.execute(
                    """
                UPDATE predictions 
                SET actual_home = ?, actual_away = ?, earned_score = ?, status = 'FINISHED'
                WHERE match_id = ? AND user_name = ?
                """,
                    (act_h, act_a, earned, m_id, u_name),
                )
                conn.commit()

all_users = pd.read_sql_query(
    "SELECT DISTINCT user_name FROM predictions", conn
)["user_name"].tolist()
if user_name not in all_users and user_name != "비회원":
    all_users.append(user_name)

all_rounds = sorted(
    list(
        set(
            m["matchday"] for m in raw_matches if m.get("matchday") is not None
        )
    )
)

for u in all_users:
    for r in all_rounds:
        r_preds = pd.read_sql_query(
            "SELECT * FROM predictions WHERE user_name = ? AND match_round = ? AND status = 'FINISHED'",
            conn,
            params=(u, r),
        )
        if not r_preds.empty:
            total_r_matches = len(r_preds)
            win_hits_count = 0
            exact_hits_count = 0

            for _, row in r_preds.iterrows():
                act_w = (
                    "HOME"
                    if row["actual_home"] > row["actual_away"]
                    else (
                        "AWAY"
                        if row["actual_away"] > row["actual_home"]
                        else "DRAW"
                    )
                )
                if row["pred_winner"] == act_w:
                    win_hits_count += 1
                if (
                    row["pred_home"] == row["actual_home"]
                    and row["pred_away"] == row["actual_away"]
                ):
                    exact_hits_count += 1

            round_bonus = 0
            if win_hits_count == 0:
                round_bonus = -10
            elif win_hits_count == total_r_matches:
                if exact_hits_count == total_r_matches:
                    round_bonus = 10 * total_r_matches
                else:
                    round_bonus = 10

            cursor.execute(
                """
            INSERT OR REPLACE INTO round_bonus (user_name, match_round, bonus_score)
            VALUES (?, ?, ?)
            """,
                (u, r, round_bonus),
            )
            conn.commit()

finished_df = pd.read_sql_query(
    "SELECT * FROM predictions WHERE user_name = ? AND status = 'FINISHED'",
    conn,
    params=(user_name,),
)
total_predicted = len(finished_df)
win_hits = 0
exact_hits = 0

if total_predicted > 0:
    for _, r in finished_df.iterrows():
        act_w = (
            "HOME"
            if r["actual_home"] > r["actual_away"]
            else ("AWAY" if r["actual_away"] > r["actual_home"] else "DRAW")
        )
        if r["pred_winner"] == act_w:
            win_hits += 1
        if (
            r["pred_home"] == r["actual_home"]
            and r["pred_away"] == r["actual_away"]
        ):
            exact_hits += 1

    win_acc = (win_hits / total_predicted) * 100
else:
    win_acc = 0.0

user_score_df = pd.read_sql_query(
    "SELECT SUM(earned_score) as total FROM predictions WHERE user_name = ?",
    conn,
    params=(user_name,),
)
base_score = (
    int(user_score_df["total"].iloc[0])
    if user_score_df["total"].iloc[0] is not None
    else 0
)

bonus_score_df = pd.read_sql_query(
    "SELECT SUM(bonus_score) as total FROM round_bonus WHERE user_name = ?",
    conn,
    params=(user_name,),
)
total_bonus_score = (
    int(bonus_score_df["total"].iloc[0])
    if bonus_score_df["total"].iloc[0] is not None
    else 0
)

current_user_score = base_score + total_bonus_score

perfect_kill_df = pd.read_sql_query(
    "SELECT COUNT(*) as count FROM round_bonus WHERE user_name = ? AND bonus_score >= 10 AND bonus_score % 10 = 0 AND bonus_score != 10",
    conn,
    params=(user_name,),
)
perfect_kill_hits = (
    int(perfect_kill_df["count"].iloc[0])
    if not perfect_kill_df.empty
    else 0
)

# ==========================================
# 5. 최상단: 내 요약 메트릭
# ==========================================
m_col1, m_col2, m_col3, m_col4 = st.columns([1, 1, 1, 1])

with m_col1:
    st.metric("내 현재 점수", f"{current_user_score} 점")

with m_col2:
    st.metric(
        "🎯 승무패 적중률",
        f"{win_acc:.1f}%",
        f"{win_hits} / {total_predicted} 경기 적중",
    )
    st.progress(min(win_acc / 100.0, 1.0))

with m_col3:
    st.metric(
        "🎯 스코어 적중 횟수",
        f"{exact_hits} 회",
        f"{total_predicted} 경기 중 완벽 적중",
    )

with m_col4:
    st.metric(
        "🔥 퍼펙트 올킬 횟수",
        f"{perfect_kill_hits} 회",
        "라운드 전경기 스코어 적중",
    )

st.divider()

rule_data = {
    "항목": [
        "승무패 적중",
        "스코어 적중",
        "라운드 올다이",
        "라운드 올킬",
        "라운드 퍼펙트 올킬",
        "예측 마감 시간",
    ],
    "획득 점수 / 조건": [
        "+1점",
        "+4점 추가 (총 5점)",
        "-10점 감점",
        "+10점 보너스",
        "+(10 × 경기 수)점 보너스",
        "경기 시작 10분 전 마감",
    ],
    "설명": [
        "경기별 승/무/패 예측 성공 시 기본 점수",
        "스코어까지 정확하게 적중할 시 부여",
        "해당 라운드 제출한 모든 경기의 승무패를 틀렸을 경우 (0 적중)",
        "해당 라운드 제출한 모든 경기의 승무패를 맞췄을 경우",
        "해당 라운드 제출한 모든 경기의 승무패와 스코어를 전부 맞췄을 경우",
        "경기 시작 10분 전부터는 신규 제출 및 수정이 불가합니다.",
    ],
}

# ==========================================
# 6. 메인 콘텐츠
# ==========================================

# ------------------------------------------
# 메뉴 1: 경기 예측
# ------------------------------------------
if nav_choice == "🔮 경기 예측":
    st.subheader("📖 점수 산정 규칙 요약")
    st.table(pd.DataFrame(rule_data))
    
    st.divider()

    st.subheader("🗓️ 빅6 경기 라운드별 예측")

    if not st.session_state["logged_in_user"]:
        st.info("💡 로그인 후 승부예측에 참여해보세요!")

    unlocked_rounds = []
    for r in all_rounds:
        unlocked_rounds.append(r)
        r_matches = [m for m in raw_matches if m.get("matchday") == r]
        all_finished = len(r_matches) > 0 and all(m.get("status") == "FINISHED" for m in r_matches)
        if not all_finished:
            break

    selected_round = st.selectbox("라운드 선택", unlocked_rounds, index=len(unlocked_rounds) - 1)

    user_preds_df = pd.read_sql_query(
        "SELECT * FROM predictions WHERE user_name = ? AND match_round = ?",
        conn,
        params=(user_name, selected_round),
    )
    user_preds = {
        row["match_id"]: row for _, row in user_preds_df.iterrows()
    }

    round_matches = [
        m for m in raw_matches if m.get("matchday") == selected_round
    ]
    big6_match_count = 0

    for match in round_matches:
        m_id = str(match["id"])
        eng_home = match["homeTeam"]["name"]
        eng_away = match["awayTeam"]["name"]

        home = get_kor_name(eng_home)
        away = get_kor_name(eng_away)

        home_logo = get_team_logo(home, match["homeTeam"].get("crest"))
        away_logo = get_team_logo(away, match["awayTeam"].get("crest"))

        if not is_big6_match(home, away):
            continue

        big6_match_count += 1
        status = match["status"]
        match_date = match.get("utcDate")
        kst_time = convert_to_kst(match_date)
        match_title = f"{home} vs {away}"

        locked = is_match_locked(match_date) or status == "FINISHED"

        prev_pred = user_preds.get(m_id)
        has_pred = prev_pred is not None

        pred_tag = " [제출 완료 ✅]" if has_pred else ""
        lock_tag = " [🔒 마감됨]" if locked and status != "FINISHED" else ""

        match_odds = odds_data.get(
            f"{eng_home} vs {eng_away}",
            {"home": 1.85, "away": 3.60, "draw": 3.30},
        )

        with st.expander(
            f"⚽ [{kst_time}] **{match_title}** ({status}){pred_tag}{lock_tag}",
            expanded=(status in ["SCHEDULED", "TIMED"] and not locked),
        ):
            if has_pred:
                p_win_txt = (
                    f"{home} 승"
                    if prev_pred["pred_home"] > prev_pred["pred_away"]
                    else (
                        f"{away} 승"
                        if prev_pred["pred_away"] > prev_pred["pred_home"]
                        else "무승부"
                    )
                )
                st.success(
                    f"📝 **내 제출 예측:** {home} {prev_pred['pred_home']} : {prev_pred['pred_away']} {away} ({p_win_txt})"
                )

            if locked and status != "FINISHED":
                st.warning(
                    "⏰ **경기 시작 10분 전으로 예측 제출 및 수정이 마감되었습니다.**"
                )

            default_ph = int(prev_pred["pred_home"]) if has_pred else 0
            default_pa = int(prev_pred["pred_away"]) if has_pred else 0

            c_home, c_vs, c_away = st.columns([1, 0.8, 1])

            with c_home:
                st.markdown(
                    f"""
<div style="display: flex; flex-direction: column; align-items: center; justify-content: flex-start; text-align: center;">
    <img src="{home_logo}" width="65" height="65" style="object-fit: contain; margin-bottom: 6px;"/>
    <div style="font-size: 1.2rem; font-weight: bold; color: #ffffff; line-height: 1.2; margin-bottom: 4px;">{home}</div>
    <div style="font-size: 0.9rem; color: #a0a0a0;">승리 배당: <b style="color: #ffffff;">{match_odds['home']}x</b></div>
</div>
""",
                    unsafe_allow_html=True,
                )

            with c_vs:
                st.markdown(
                    f"""
<div style="display: flex; flex-direction: column; align-items: center; justify-content: flex-start; text-align: center;">
    <div style="height: 65px; margin-bottom: 6px;"></div>
    <div style="font-size: 1.2rem; font-weight: 800; color: #ffffff; line-height: 1.2; margin-bottom: 4px;">VS</div>
    <div style="font-size: 0.9rem; color: #a0a0a0;">무승부 배당: <b style="color: #ffffff;">{match_odds['draw']}x</b></div>
</div>
""",
                    unsafe_allow_html=True,
                )

            with c_away:
                st.markdown(
                    f"""
<div style="display: flex; flex-direction: column; align-items: center; justify-content: flex-start; text-align: center;">
    <img src="{away_logo}" width="65" height="65" style="object-fit: contain; margin-bottom: 6px;"/>
    <div style="font-size: 1.2rem; font-weight: bold; color: #ffffff; line-height: 1.2; margin-bottom: 4px;">{away}</div>
    <div style="font-size: 0.9rem; color: #a0a0a0;">승리 배당: <b style="color: #ffffff;">{match_odds['away']}x</b></div>
</div>
""",
                    unsafe_allow_html=True,
                )

            st.write("")

            col_input1, col_space, col_input2 = st.columns([2, 1, 2])
            with col_input1:
                p_home = st.number_input(
                    f"{home} 예상 골",
                    min_value=0,
                    value=default_ph,
                    key=f"ph_{m_id}",
                    disabled=locked or (st.session_state["logged_in_user"] is None),
                )
            with col_input2:
                p_away = st.number_input(
                    f"{away} 예상 골",
                    min_value=0,
                    value=default_pa,
                    key=f"pa_{m_id}",
                    disabled=locked or (st.session_state["logged_in_user"] is None),
                )

            selected_odds = (
                match_odds["home"]
                if p_home > p_away
                else (match_odds["away"] if p_away > p_home else match_odds["draw"])
            )

            if not locked:
                btn_label = "📌 예측 수정하기" if has_pred else "📌 예측 제출"
                if st.button(btn_label, key=f"btn_{m_id}", disabled=(st.session_state["logged_in_user"] is None)):
                    p_winner = (
                        "HOME"
                        if p_home > p_away
                        else ("AWAY" if p_away > p_home else "DRAW")
                    )

                    cursor.execute(
                        """
                    INSERT OR REPLACE INTO predictions 
                    (user_name, match_id, match_round, home_team, away_team, pred_home, pred_away, pred_winner, odds, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                        (
                            user_name,
                            m_id,
                            selected_round,
                            home,
                            away,
                            p_home,
                            p_away,
                            p_winner,
                            selected_odds,
                            status,
                        ),
                    )
                    conn.commit()
                    st.success(
                        f"[{user_name}]님의 '{match_title}' 예측이 저장되었습니다!"
                    )
                    st.rerun()
            else:
                if status == "FINISHED":
                    act_h = match["score"]["fullTime"]["home"]
                    act_a = match["score"]["fullTime"]["away"]
                    st.write(
                        f"🔒 종료된 경기입니다. (실제 스코어: **{act_h} : {act_a}**)"
                    )

    if big6_match_count == 0:
        st.info("해당 라운드에는 빅6 팀의 경기가 없습니다.")

# ------------------------------------------
# 메뉴 2: 마이 리포트
# ------------------------------------------
elif nav_choice == "📊 마이 리포트":
    st.subheader(f"📊 [{user_name}] 님의 예측 정산 리포트")

    df_updated = pd.read_sql_query(
        "SELECT * FROM predictions WHERE user_name = ? ORDER BY match_round ASC",
        conn,
        params=(user_name,),
    )

    if not df_updated.empty:
        m1, m2, m3 = st.columns(3)
        m1.metric("총 획득 점수", f"{current_user_score} 점")
        m2.metric("종료된 예측 경기", f"{total_predicted} 경기")
        m3.metric("승무패 적중률", f"{win_acc:.1f}%")

        st.divider()

        st.subheader("📋 내 상세 예측 및 정산 내역")

        for r_num in sorted(df_updated["match_round"].unique()):
            st.markdown(f"#### 🏆 {r_num} 라운드 정산 상세")
            r_df = df_updated[df_updated["match_round"] == r_num]

            report_list = []
            for _, r in r_df.iterrows():
                h_team, a_team = r["home_team"], r["away_team"]
                pred_str = f"{r['pred_home']} : {r['pred_away']}"
                
                if r["status"] == "FINISHED":
                    act_str = f"{r['actual_home']} : {r['actual_away']}"
                    
                    act_w = "HOME" if r["actual_home"] > r["actual_away"] else ("AWAY" if r["actual_away"] > r["actual_home"] else "DRAW")
                    win_hit = r["pred_winner"] == act_w
                    exact_hit = (r["pred_home"] == r["actual_home"]) and (r["pred_away"] == r["actual_away"])
                    
                    if exact_hit:
                        result_tag = "🎯 퍼펙트 적중 (+5점)"
                    elif win_hit:
                        result_tag = "✅ 승무패 적중 (+1점)"
                    else:
                        result_tag = "❌ 적중 실패 (0점)"
                else:
                    act_str = "경기 진행 전"
                    result_tag = "⏳ 대기 중"

                report_list.append({
                    "매치": f"{h_team} vs {a_team}",
                    "내 예측": pred_str,
                    "실제 스코어": act_str,
                    "정산 결과": result_tag,
                    "획득 점수": f"{r['earned_score']} 점",
                    "상태": "종료됨" if r["status"] == "FINISHED" else "예정됨"
                })

            st.dataframe(pd.DataFrame(report_list), use_container_width=True, hide_index=True)

    else:
        st.info(
            f"[{user_name}] 님의 제출된 예측 내역이 없습니다. 먼저 로그인 후 '경기 예측' 메뉴에서 예측을 제출해 보세요!"
        )

# ------------------------------------------
# 메뉴 3: 🏆 통합 순위표
# ------------------------------------------
elif nav_choice == "🏆 통합 순위표":
    st.subheader("🏆 전체 유저 순위 및 명예의 전당")

    leaderboard_data = []

    for u in all_users:
        if u == "비회원" or u == "축구왕":
            continue

        u_finished = pd.read_sql_query(
            "SELECT * FROM predictions WHERE user_name = ? AND status = 'FINISHED'",
            conn,
            params=(u,),
        )
        u_total_p = len(u_finished)

        u_win_h = 0
        u_exact_h = 0

        if u_total_p > 0:
            for _, r in u_finished.iterrows():
                act_w = (
                    "HOME"
                    if r["actual_home"] > r["actual_away"]
                    else (
                        "AWAY"
                        if r["actual_away"] > r["actual_home"]
                        else "DRAW"
                    )
                )
                if r["pred_winner"] == act_w:
                    u_win_h += 1
                if (
                    r["pred_home"] == r["actual_home"]
                    and r["pred_away"] == r["actual_away"]
                ):
                    u_exact_h += 1
            u_win_acc = round((u_win_h / u_total_p) * 100, 1)
        else:
            u_win_acc = 0.0

        u_base_s = (
            pd.read_sql_query(
                "SELECT SUM(earned_score) as total FROM predictions WHERE user_name = ?",
                conn,
                params=(u,),
            )["total"].iloc[0]
            or 0
        )
        u_bonus_s = (
            pd.read_sql_query(
                "SELECT SUM(bonus_score) as total FROM round_bonus WHERE user_name = ?",
                conn,
                params=(u,),
            )["total"].iloc[0]
            or 0
        )
        u_total_score = int(u_base_s + u_bonus_s)

        u_bonus_df = pd.read_sql_query(
            "SELECT * FROM round_bonus WHERE user_name = ?",
            conn,
            params=(u,),
        )
        all_die_cnt = (
            len(u_bonus_df[u_bonus_df["bonus_score"] == -10])
            if not u_bonus_df.empty
            else 0
        )
        all_kill_cnt = (
            len(u_bonus_df[u_bonus_df["bonus_score"] >= 10])
            if not u_bonus_df.empty
            else 0
        )

        leaderboard_data.append({
            "유저 이름": u,
            "총 점수": u_total_score,
            "예측 경기 수": u_total_p,
            "승무패 적중률(%)": u_win_acc,
            "스코어 적중(회)": u_exact_h,
            "올킬 횟수(회)": all_kill_cnt,
            "올다이 횟수(회)": all_die_cnt,
        })

    lb_df = pd.DataFrame(leaderboard_data)

    rank_tab1, rank_tab2, rank_tab3 = st.tabs(
        ["📊 종합 지표 순위표", "⚽ 팀별 적중률 순위표", "🏅 명예의 전당 (TOP 1)"]
    )

    with rank_tab1:
        st.markdown("#### 🥇 지표별 순위 검색")
        sort_option = st.selectbox(
            "순위를 매길 지표를 선택하세요:",
            [
                "총 점수",
                "승무패 적중률(%)",
                "스코어 적중(회)",
                "올킬 횟수(회)",
                "올다이 횟수(회)",
            ],
            key="sort_option_lb"
        )

        if not lb_df.empty:
            sorted_lb_df = lb_df.sort_values(
                by=sort_option, ascending=(sort_option == "올다이 횟수(회)")
            ).reset_index(drop=True)
            sorted_lb_df.index = sorted_lb_df.index + 1
            st.dataframe(sorted_lb_df, use_container_width=True)
        else:
            st.info("제출된 유저 데이터가 없습니다.")

    with rank_tab2:
        st.markdown("#### ⚽ 빅6 팀별 최강 예측가 순위")
        target_team = st.selectbox("팀을 선택하세요:", BIG6_TEAMS_KOR, key="target_team_lb")

        all_finished_preds = pd.read_sql_query(
            "SELECT * FROM predictions WHERE status = 'FINISHED'", conn
        )

        team_user_rank = []
        for u in all_users:
            if u == "비회원" or u == "축구왕":
                continue
            u_t_matches = all_finished_preds[
                (all_finished_preds["user_name"] == u)
                & (
                    (all_finished_preds["home_team"] == target_team)
                    | (all_finished_preds["away_team"] == target_team)
                )
            ]
            u_t_cnt = len(u_t_matches)

            if u_t_cnt > 0:
                u_t_hits = 0
                for _, tr in u_t_matches.iterrows():
                    act_w = (
                        "HOME"
                        if tr["actual_home"] > tr["actual_away"]
                        else (
                            "AWAY"
                            if tr["actual_away"] > tr["actual_home"]
                            else "DRAW"
                        )
                    )
                    if tr["pred_winner"] == act_w:
                        u_t_hits += 1
                u_t_acc = round((u_t_hits / u_t_cnt) * 100, 1)
            else:
                u_t_hits = 0
                u_t_acc = 0.0

            team_user_rank.append({
                "유저 이름": u,
                f"{target_team} 경기 예측 수": u_t_cnt,
                "적중 수": u_t_hits,
                "적중률(%)": u_t_acc,
            })

        t_rank_df = pd.DataFrame(team_user_rank)
        if not t_rank_df.empty:
            sorted_t_rank = t_rank_df.sort_values(
                by=["적중률(%)", f"{target_team} 경기 예측 수"],
                ascending=[False, False],
            ).reset_index(drop=True)
            sorted_t_rank.index = sorted_t_rank.index + 1
            st.dataframe(sorted_t_rank, use_container_width=True)

    with rank_tab3:
        if not lb_df.empty:
            top_c1, top_c2 = st.columns(2)
            top_c3, top_c4 = st.columns(2)

            top_score_user = lb_df.sort_values(
                by="총 점수", ascending=False
            ).iloc[0]
            top_acc_user = lb_df.sort_values(
                by="승무패 적중률(%)", ascending=False
            ).iloc[0]
            top_exact_user = lb_df.sort_values(
                by="스코어 적중(회)", ascending=False
            ).iloc[0]
            top_allkill_user = lb_df.sort_values(
                by="올킬 횟수(회)", ascending=False
            ).iloc[0]

            top_c1.metric(
                "🏆 종합 점수 1위",
                f"{top_score_user['유저 이름']}",
                f"{top_score_user['총 점수']} 점",
            )
            top_c2.metric(
                "🎯 적중률 킹",
                f"{top_acc_user['유저 이름']}",
                f"{top_acc_user['승무패 적중률(%)']}%",
            )
            top_c3.metric(
                "⚽ 정밀 예측가 (스코어 적중 1위)",
                f"{top_exact_user['유저 이름']}",
                f"{top_exact_user['스코어 적중(회)']}회 달성",
            )
            top_c4.metric(
                "👑 올킬 킹",
                f"{top_allkill_user['유저 이름']}",
                f"{top_allkill_user['올킬 횟수(회)']}회 달성",
            )

# ------------------------------------------
# 메뉴 4: 팀별 분석
# ------------------------------------------
elif nav_choice == "⚽ 팀별 분석":
    st.subheader(f"⚽ [{user_name}] 님의 빅6 팀별 예측 통계")

    if total_predicted > 0:
        team_stats = []

        for team_kor in BIG6_TEAMS_KOR:
            team_matches = finished_df[
                (finished_df["home_team"] == team_kor)
                | (finished_df["away_team"] == team_kor)
            ]
            t_count = len(team_matches)

            if t_count > 0:
                t_win_hits = 0
                t_exact_hits = 0

                for _, r in team_matches.iterrows():
                    act_w = (
                        "HOME"
                        if r["actual_home"] > r["actual_away"]
                        else (
                            "AWAY"
                            if r["actual_away"] > r["actual_home"]
                            else "DRAW"
                        )
                    )
                    if r["pred_winner"] == act_w:
                        t_win_hits += 1
                    if (
                        r["pred_home"] == r["actual_home"]
                        and r["pred_away"] == r["actual_away"]
                    ):
                        t_exact_hits += 1

                t_win_acc = round((t_win_hits / t_count) * 100, 1)
            else:
                t_win_hits = 0
                t_exact_hits = 0
                t_win_acc = 0.0

            team_stats.append({
                "팀명": team_kor,
                "예측 완료 경기 수": t_count,
                "승무패 적중 수": t_win_hits,
                "승무패 적중률(%)": t_win_acc,
                "스코어 정밀 적중 수": t_exact_hits,
            })

        st.dataframe(pd.DataFrame(team_stats), use_container_width=True, hide_index=True)
    else:
        st.info("아직 정산 완료된 경기 데이터가 없어 통계를 집계할 수 없습니다.")