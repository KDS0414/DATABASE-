# =====================================================
# 우리 동네 학원 찾기 (외부 공개용 · 예시 지도)
#  - 실행: 같은 폴더의 "학원찾기_실행.bat" 더블클릭
#  - DB 접속 정보는 관리 페이지와 같은 db_config.json을 함께 씀
#  - 실제 지도가 아니라 동작구를 단순하게 그린 '예시 지도'
#    주소에 들어 있는 동네 이름(상도·노량진 등)을 보고 그 근처에 학원을 표시함
# =====================================================
import json
import os

import altair as alt
import pandas as pd
import pymysql
import streamlit as st

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "db_config.json")
DEFAULT_CONFIG = {"host": "localhost", "port": 3306, "user": "root", "password": "", "database": "학원내부관리"}

st.set_page_config(page_title="우리 동네 학원 찾기", page_icon="🗺️", layout="wide")


# =====================================================
# DB 연결 (관리 페이지와 같은 방식)
# =====================================================
def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return {**DEFAULT_CONFIG, **json.load(f)}
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def connect(cfg=None):
    cfg = cfg or st.session_state["db"]
    return pymysql.connect(host=cfg["host"], port=int(cfg["port"]), user=cfg["user"],
                           password=cfg["password"], database=cfg["database"], charset="utf8mb4")


def setup_screen(error=None):
    st.title("🔌 데이터베이스 연결 설정")
    st.write("MySQL Workbench에 접속할 때 쓰는 정보를 입력하세요. 한 번 저장하면 다음부터 자동으로 연결돼요.")
    if error:
        st.error(f"연결 실패: {error}")
    cfg = load_config() or DEFAULT_CONFIG
    with st.form("setup"):
        a, b = st.columns(2)
        host = a.text_input("호스트", cfg["host"])
        port = b.number_input("포트", value=int(cfg["port"]), step=1)
        user = a.text_input("사용자", cfg["user"])
        pw = b.text_input("비밀번호", cfg["password"], type="password")
        db = st.text_input("스키마(데이터베이스) 이름", cfg["database"])
        if st.form_submit_button("연결 테스트 후 저장"):
            new = {"host": host, "port": int(port), "user": user, "password": pw, "database": db}
            try:
                connect(new).close()
            except pymysql.err.MySQLError as e:
                st.error(f"연결 실패: {e.args[-1]}")
            else:
                with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                    json.dump(new, f, ensure_ascii=False, indent=2)
                st.session_state["db"] = new
                st.rerun()
    st.stop()


if "db" not in st.session_state:
    cfg = load_config()
    if cfg is None:
        setup_screen()
    try:
        connect(cfg).close()
        st.session_state["db"] = cfg
    except pymysql.err.MySQLError as e:
        setup_screen(e.args[-1])


def query(sql, params=()):
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
    finally:
        conn.close()


# =====================================================
# 예시 지도 그리기용 데이터 (가로 0~100, 세로 0~70)
# =====================================================
RIVER = pd.DataFrame([{"x": 0, "x2": 100, "y": 63, "y2": 70}])
PARKS = pd.DataFrame([
    {"name": "보라매공원", "x": 3, "x2": 17, "y": 8, "y2": 20},
    {"name": "국립서울현충원", "x": 84, "x2": 98, "y": 42, "y2": 56},
    {"name": "노량진근린공원", "x": 44, "x2": 54, "y": 46, "y2": 52},
])
ROADS = pd.DataFrame(
    [{"road": "노량진로", "o": i, "x": x, "y": y} for i, (x, y) in enumerate([(0, 58), (40, 58), (70, 59), (100, 60)])] +
    [{"road": "상도로", "o": i, "x": x, "y": y} for i, (x, y) in enumerate([(38, 58), (40, 44), (48, 33), (58, 22), (64, 6)])] +
    [{"road": "장승배기로", "o": i, "x": x, "y": y} for i, (x, y) in enumerate([(14, 31), (32, 40), (40, 44)])] +
    [{"road": "동작대로", "o": i, "x": x, "y": y} for i, (x, y) in enumerate([(80, 61), (81, 30), (80, 2)])] +
    [{"road": "사당로", "o": i, "x": x, "y": y} for i, (x, y) in enumerate([(58, 22), (70, 26), (81, 30), (98, 33)])]
)
STATIONS = pd.DataFrame([
    {"name": "노량진역", "x": 38, "y": 58}, {"name": "흑석역", "x": 64, "y": 59},
    {"name": "장승배기역", "x": 32, "y": 40}, {"name": "상도역", "x": 48, "y": 33},
    {"name": "숭실대입구역", "x": 58, "y": 22}, {"name": "신대방삼거리역", "x": 15, "y": 31},
    {"name": "이수역", "x": 81, "y": 30}, {"name": "사당역", "x": 80, "y": 9},
])
# 주소에 이 단어가 있으면 → 그 근처에 표시
ANCHORS = [("노량진", 26, 53), ("흑석", 62, 52), ("장승배기", 22, 46), ("상도", 54, 37),
           ("숭실", 55, 16), ("신대방", 15, 25), ("대방", 22, 52), ("이수", 76, 36),
           ("사당", 74, 12), ("동작", 70, 45)]
SPREAD = [(0, 0), (0, -6), (0, 6), (0, -12), (16, 0), (16, -6), (16, 6), (16, -12)]
FIELD_COLOR = {"교과": "#2F5D9E", "어학": "#2E7D5B", "예체능": "#B26A00", "기타": "#8E3B8E"}


def place(df):
    """주소의 동네 이름으로 예시 지도 위 위치를 정함 (같은 동네는 조금씩 비켜서)"""
    used = {}
    xs, ys = [], []
    for addr in df["address"]:
        ax, ay = next(((x, y) for k, x, y in ANCHORS if k in addr), (50, 30))
        n = used.get((ax, ay), 0)
        used[(ax, ay)] = n + 1
        dx, dy = SPREAD[n % len(SPREAD)]
        xs.append(ax + dx + (n // len(SPREAD)) * 3)
        ys.append(ay + dy)
    return df.assign(x=xs, y=ys)


def draw_map(acad, picked):
    X = lambda f="x": alt.X(f"{f}:Q", scale=alt.Scale(domain=[0, 100]), axis=None)
    Y = lambda f="y": alt.Y(f"{f}:Q", scale=alt.Scale(domain=[0, 70]), axis=None)
    river = alt.Chart(RIVER).mark_rect(color="#BFD9F2").encode(x=X(), x2="x2", y=Y(), y2="y2")
    river_t = alt.Chart(pd.DataFrame([{"x": 12, "y": 66.5, "t": "한 강"}])).mark_text(
        color="#5B8DB8", fontSize=14, fontWeight="bold").encode(x=X(), y=Y(), text="t")
    parks = alt.Chart(PARKS).mark_rect(color="#CFE6C4", cornerRadius=6).encode(x=X(), x2="x2", y=Y(), y2="y2")
    parks_t = alt.Chart(PARKS.assign(cx=(PARKS.x + PARKS.x2) / 2, cy=(PARKS.y + PARKS.y2) / 2)).mark_text(
        color="#5E8C4E", fontSize=11).encode(x=X("cx"), y=Y("cy"), text="name")
    road_out = alt.Chart(ROADS).mark_line(color="#D9D2C3", strokeWidth=11, strokeCap="round").encode(
        x=X(), y=Y(), detail="road", order="o")
    road_in = alt.Chart(ROADS).mark_line(color="white", strokeWidth=7, strokeCap="round").encode(
        x=X(), y=Y(), detail="road", order="o")
    stations = alt.Chart(STATIONS).mark_square(size=70, color="#666", stroke="white", strokeWidth=1.5).encode(x=X(), y=Y())
    stations_t = alt.Chart(STATIONS).mark_text(dy=-11, fontSize=10, color="#777").encode(x=X(), y=Y(), text="name")

    pts = acad.assign(sel=acad["academy_id"] == picked,
                      size=lambda d: d["sel"].map({True: 900, False: 420}),
                      fee=lambda d: d["min_fee"].map(lambda v: "-" if pd.isna(v) else f"월 {int(v):,}원~"))
    pick = alt.selection_point(name="pick", fields=["academy_id"], on="click")
    marks = alt.Chart(pts).mark_circle(opacity=1, stroke="white", strokeWidth=3, cursor="pointer").encode(
        x=X(), y=Y(),
        size=alt.Size("size:Q", scale=None, legend=None),
        color=alt.Color("field:N", title="분야",
                        scale=alt.Scale(domain=list(FIELD_COLOR), range=list(FIELD_COLOR.values())),
                        legend=alt.Legend(orient="bottom-right", fillColor="white", padding=8)),
        tooltip=[alt.Tooltip("academy_name:N", title="학원"), alt.Tooltip("field:N", title="분야"),
                 alt.Tooltip("fee:N", title="수강료")],
    ).add_params(pick)
    names = alt.Chart(pts).mark_text(align="left", dx=15, fontSize=12, fontWeight="bold", color="#222").encode(
        x=X(), y=Y(), text="academy_name")
    return (alt.layer(river, river_t, parks, parks_t, road_out, road_in, stations, stations_t, marks, names)
            .properties(height=520)
            .configure_view(strokeWidth=0, fill="#F6F3EC"))


def clicked_id(event):
    """지도에서 클릭한 학원 ID 꺼내기 (없으면 None)"""
    try:
        sel = event["selection"]["pick"]
    except (KeyError, TypeError, AttributeError):
        return None
    if isinstance(sel, list) and sel and isinstance(sel[0], dict) and "academy_id" in sel[0]:
        return int(sel[0]["academy_id"])
    if isinstance(sel, dict) and sel.get("academy_id"):
        v = sel["academy_id"]
        return int(v[0] if isinstance(v, list) else v)
    return None


# =====================================================
# 화면
# =====================================================
st.title("🗺️ 우리 동네 학원 찾기")
st.caption("지도의 학원을 클릭하면 오른쪽에 과정별 수강료 · 출석률 · 평균 성적이 나와요. (위치는 예시 지도 기준)")

regions = query("SELECT DISTINCT region FROM ACADEMY ORDER BY region")["region"].tolist()
fields = query("SELECT DISTINCT field FROM ACADEMY ORDER BY field")["field"].tolist()
f1, f2, f3 = st.columns([1, 1, 2])
region = f1.selectbox("지역", regions) if regions else None
field = f2.selectbox("분야", ["전체"] + fields)
kw = f3.text_input("학원명 · 과정명 검색", placeholder="예: 수학, 영어, 바른")

acad = query("""
    SELECT a.academy_id, a.academy_name, a.field, a.region, a.address, a.phone, a.intro,
           COUNT(DISTINCT co.course_id) AS course_cnt, MIN(c.fee) AS min_fee, MAX(c.fee) AS max_fee
    FROM ACADEMY a
    LEFT JOIN COURSE co ON co.academy_id = a.academy_id
    LEFT JOIN CLASS c   ON c.course_id = co.course_id
    WHERE a.region = %s AND (%s = '전체' OR a.field = %s)
      AND (%s = '' OR a.academy_name LIKE %s OR co.course_name LIKE %s)
    GROUP BY a.academy_id, a.academy_name, a.field, a.region, a.address, a.phone, a.intro
    ORDER BY a.academy_id""", (region, field, field, kw, f"%{kw}%", f"%{kw}%"))
acad = place(acad)
ids = acad["academy_id"].astype(int).tolist()

# 지도 클릭과 목록의 '상세 보기' 버튼 중 마지막으로 누른 것을 선택으로
picked = st.session_state.get("picked")
if picked not in ids:
    picked = None

left, right = st.columns([3, 2], gap="large")
with left:
    if acad.empty:
        st.info("조건에 맞는 학원이 없어요.")
        event = None
    else:
        event = st.altair_chart(draw_map(acad, picked), use_container_width=True, on_select="rerun", key="map")
    clicked = clicked_id(event)
    if clicked is not None and clicked != st.session_state.get("last_click"):
        st.session_state["last_click"] = clicked
        st.session_state["picked"] = clicked
        st.rerun()
    if clicked is None:
        st.session_state["last_click"] = None

    st.markdown(f"**검색 결과 {len(acad)}곳**")
    for r in acad.itertuples():
        a, b, c = st.columns([3, 2, 1])
        a.markdown(f"**{r.academy_name}** · {r.field}  \n📍 {r.address}")
        b.write(f"과정 {int(r.course_cnt)}개" + ("" if pd.isna(r.min_fee) else f" · 월 {int(r.min_fee):,}~{int(r.max_fee):,}원"))
        if c.button("상세 보기", key=f"d{r.academy_id}"):
            st.session_state["picked"] = int(r.academy_id)
            st.rerun()

with right:
    if picked is None:
        st.markdown("#### 👈 지도에서 학원을 클릭하세요")
        st.caption("또는 아래 목록의 '상세 보기'를 눌러도 돼요.")
    else:
        a = acad[acad["academy_id"] == picked].iloc[0]
        with st.container(border=True):
            st.markdown(f"### {a['academy_name']}")
            st.markdown(f"`{a['field']}`  ·  📍 {a['address']}  \n☎ {a['phone']}")
            if a["intro"]:
                st.caption(a["intro"])
            detail = query("""
                SELECT co.course_id, co.course_name AS 교육과정, co.textbook AS 교재, co.total_sessions AS 총회차,
                       MIN(c.fee) AS 수강료,
                       (SELECT ROUND(SUM(CASE WHEN at.status IN ('출석','지각') THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1)
                          FROM ATTENDANCE at JOIN ENROLLMENT e ON at.enroll_id = e.enroll_id
                          JOIN CLASS c2 ON e.class_id = c2.class_id WHERE c2.course_id = co.course_id) AS 출석률,
                       (SELECT ROUND(AVG(sc.score), 1)
                          FROM SCORE sc JOIN ENROLLMENT e ON sc.enroll_id = e.enroll_id
                          JOIN CLASS c2 ON e.class_id = c2.class_id
                         WHERE c2.course_id = co.course_id AND sc.exam_type = '내신') AS 내신평균
                FROM COURSE co JOIN CLASS c ON c.course_id = co.course_id
                WHERE co.academy_id = %s
                GROUP BY co.course_id, co.course_name, co.textbook, co.total_sessions
                ORDER BY co.course_id""", (picked,))
            times = query("""SELECT c.course_id, c.schedule FROM CLASS c JOIN COURSE co ON c.course_id = co.course_id
                             WHERE co.academy_id = %s""", (picked,))
            att = detail["출석률"].dropna().astype(float)
            m1, m2, m3 = st.columns(3)
            m1.metric("운영 과정", f"{len(detail)}개")
            m2.metric("최저 수강료", "-" if detail.empty else f"{int(detail['수강료'].min()) // 10000}만원")
            m3.metric("평균 출석률", "-" if att.empty else f"{att.mean():.0f}%")
            if not detail.empty:
                sched = times.groupby("course_id")["schedule"].apply(" / ".join)
                detail["수업 시간"] = detail["course_id"].map(sched)
                detail["수강료"] = detail["수강료"].map(lambda v: f"{int(v):,}원")
                detail["출석률"] = detail["출석률"].map(lambda v: "-" if pd.isna(v) else f"{float(v):.0f}%")
                detail["내신평균"] = detail["내신평균"].map(lambda v: "시험 없음" if pd.isna(v) else f"{float(v)}점")
                detail["교재"] = detail["교재"].fillna("-")
                st.markdown("**과정별 정보**")
                st.dataframe(detail.drop(columns=["course_id"]), hide_index=True, use_container_width=True)
            st.caption("※ 출석률·평균 성적은 수강생 전체의 집계값이며, 개인 정보는 공개하지 않아요.")
