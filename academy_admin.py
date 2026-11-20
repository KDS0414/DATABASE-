# =====================================================
# 학원 내부 운영 관리 시스템 (Streamlit + MySQL)
#  - 실행: 같은 폴더의 "학원관리_실행.bat" 더블클릭
#  - 처음 실행하면 DB 접속 정보 입력 화면이 나오고, 저장 후에는 자동 접속
# =====================================================
import datetime as dt
import json
import os

import pandas as pd
import pymysql
import streamlit as st

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "db_config.json")
DEFAULT_CONFIG = {"host": "localhost", "port": 3306, "user": "root", "password": "", "database": "학원내부관리"}
STATUS = ["출석", "지각", "결석", "조퇴"]

st.set_page_config(page_title="학원 내부 관리", page_icon="🏫", layout="wide")


# =====================================================
# DB 연결 설정 (db_config.json에 저장)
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
    st.write("MySQL Workbench에 접속할 때 쓰는 정보를 입력하세요. 한 번 저장하면 다음부터는 자동으로 연결돼요.")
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


# =====================================================
# 공통 함수
# =====================================================
def query(sql, params=()):
    """SELECT 결과를 표(DataFrame)로"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
    finally:
        conn.close()


def transaction(work):
    """work(cur) 안의 SQL을 한 번에 실행. 하나라도 실패하면 전부 취소(rollback)"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            work(cur)
        conn.commit()
        return True
    except pymysql.err.IntegrityError as e:
        conn.rollback()
        st.error(f"저장하지 못했어요. 이미 있는 데이터이거나 연결된 데이터가 없어요. ({e.args[-1]})")
    except pymysql.err.MySQLError as e:
        conn.rollback()
        st.error(f"DB 오류: {e.args[-1]}")
    finally:
        conn.close()
    return False


def execute(sql, rows):
    """같은 SQL을 여러 입력값으로 실행"""
    return transaction(lambda cur: [cur.execute(sql, p) for p in rows])


def done(msg):
    st.session_state["flash"] = msg
    st.rerun()


def pick(label, df, label_col, id_col, key, where=None):
    """표에서 하나 골라 ID 돌려주기"""
    where = where or st
    if df.empty:
        where.info(f"선택할 {label}이(가) 없어요.")
        return None
    labels = df[label_col].astype(str).tolist()
    i = where.selectbox(label, range(len(labels)), format_func=lambda j: labels[j], key=key)
    return int(df.iloc[i][id_col])


def won(v):
    return f"{int(v or 0):,}원"


def show(df, **kw):
    st.dataframe(df, hide_index=True, use_container_width=True, **kw)


if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

# =====================================================
# 사이드바
# =====================================================
st.sidebar.title("🏫 학원 내부 관리")
acads = query("SELECT academy_id, academy_name FROM ACADEMY ORDER BY academy_id")
aid = pick("학원", acads, "academy_name", "academy_id", "acad", st.sidebar)
MENUS = ["📊 대시보드", "📚 수업 관리", "👦 원생 관리", "💳 수납 관리", "⚙️ 기초 정보", "🏢 학원 등록"]
menu = st.sidebar.radio("메뉴", MENUS if aid else ["🏢 학원 등록"])
if st.sidebar.button("DB 연결 설정 바꾸기"):
    st.session_state.pop("db", None)
    if os.path.exists(CONFIG_PATH):
        os.remove(CONFIG_PATH)
    st.rerun()

if aid:
    students = query("SELECT student_id, name, phone, status FROM STUDENT WHERE academy_id = %s ORDER BY name", (aid,))
    classes = query("""SELECT c.class_id, c.class_name, c.schedule, c.fee, c.teacher_id, c.course_id,
                              t.name AS teacher, co.course_name, co.total_sessions,
                              (SELECT COUNT(*) FROM CLASS_LOG l WHERE l.class_id = c.class_id) AS done
                       FROM CLASS c
                       JOIN COURSE co  ON c.course_id = co.course_id
                       JOIN TEACHER t  ON c.teacher_id = t.teacher_id
                       WHERE co.academy_id = %s ORDER BY c.class_id""", (aid,))
    active = query("""SELECT e.enroll_id, e.student_id, e.class_id, s.name, c.class_name
                      FROM ENROLLMENT e
                      JOIN STUDENT s ON e.student_id = s.student_id
                      JOIN CLASS c   ON e.class_id = c.class_id
                      WHERE s.academy_id = %s AND e.status = '수강중' ORDER BY s.name""", (aid,))
    fee_of = dict(zip(classes["class_id"].astype(int), classes["fee"].astype(int)))
    class_lbl = dict(zip(classes["class_id"].astype(int), classes["class_name"]))


def enroll_with_charge(cur, sid, cids, start, charge):
    for cid in cids:
        cur.execute("INSERT INTO ENROLLMENT (student_id, class_id, start_date, status) VALUES (%s, %s, %s, '수강중')",
                    (sid, cid, start))
        if charge:
            cur.execute("INSERT INTO PAYMENT (student_id, enroll_id, item, amount, status) VALUES (%s, %s, '수강료', %s, '미납')",
                        (sid, cur.lastrowid, fee_of[cid]))


# =====================================================
# 📊 대시보드
# =====================================================
if menu == "📊 대시보드":
    st.title(f"📊 {acads.loc[acads['academy_id'] == aid, 'academy_name'].iloc[0]} 현황")
    s = query("""SELECT
        (SELECT COUNT(*) FROM STUDENT WHERE academy_id = %s AND status = '재원') AS 재원생,
        (SELECT COUNT(*) FROM STUDENT WHERE academy_id = %s AND status = '휴원') AS 휴원생,
        (SELECT ROUND(SUM(CASE WHEN a.status IN ('출석','지각') THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1)
           FROM ATTENDANCE a JOIN ENROLLMENT e ON a.enroll_id = e.enroll_id
           JOIN STUDENT st ON e.student_id = st.student_id WHERE st.academy_id = %s) AS 출석률,
        (SELECT IFNULL(SUM(p.amount), 0) FROM PAYMENT p JOIN STUDENT st ON p.student_id = st.student_id
           WHERE st.academy_id = %s AND p.status = '미납') AS 미납""", (aid,) * 4).iloc[0]
    m = st.columns(4)
    m[0].metric("재원생", f"{int(s['재원생'])}명", f"휴원 {int(s['휴원생'])}명", delta_color="off")
    m[1].metric("운영 수업", f"{len(classes)}개")
    m[2].metric("전체 출석률", "-" if pd.isna(s["출석률"]) else f"{float(s['출석률'])}%")
    m[3].metric("미납 합계", won(s["미납"]))

    left, right = st.columns([3, 2])
    with left:
        st.subheader("수업별 진도")
        for r in classes.itertuples():
            total, d = int(r.total_sessions), int(r.done)
            st.progress(min(d / total, 1.0), text=f"**{r.class_name}** ({r.teacher}) · {d} / {total}회")
    with right:
        st.subheader("최근 결석 · 지각")
        show(query("""SELECT a.class_date AS 날짜, s.name AS 원생, c.class_name AS 수업, a.status AS 상태
                      FROM ATTENDANCE a JOIN ENROLLMENT e ON a.enroll_id = e.enroll_id
                      JOIN STUDENT s ON e.student_id = s.student_id JOIN CLASS c ON e.class_id = c.class_id
                      WHERE s.academy_id = %s AND a.status IN ('결석','지각','조퇴')
                      ORDER BY a.class_date DESC LIMIT 10""", (aid,)))
        st.subheader("미납자")
        show(query("""SELECT s.name AS 원생, s.phone AS 연락처, SUM(p.amount) AS 미납액
                      FROM PAYMENT p JOIN STUDENT s ON p.student_id = s.student_id
                      WHERE s.academy_id = %s AND p.status = '미납'
                      GROUP BY s.student_id, s.name, s.phone ORDER BY 미납액 DESC""", (aid,)))

# =====================================================
# 📚 수업 관리: 수업 하나를 골라 수강생·출결·진도·성적·수납을 한 곳에서
# =====================================================
elif menu == "📚 수업 관리":
    st.title("📚 수업 관리")
    cid = pick("수업", classes.assign(lbl=classes["class_name"] + " · " + classes["teacher"] + " · " + classes["schedule"]),
               "lbl", "class_id", "cls")
    if cid is None:
        st.stop()
    c = classes[classes["class_id"] == cid].iloc[0]
    total, done_n = int(c["total_sessions"]), int(c["done"])
    roster = active[active["class_id"] == cid]

    h = st.columns(4)
    h[0].metric("담당 강사", c["teacher"])
    h[1].metric("수강생", f"{len(roster)}명")
    h[2].metric("진도", f"{done_n} / {total}회")
    h[3].metric("월 수강료", won(c["fee"]))
    st.progress(min(done_n / total, 1.0), text=f"{c['course_name']} · 남은 수업 {max(total - done_n, 0)}회")

    t1, t2, t3, t4, t5 = st.tabs(["👥 수강생", "✅ 출결", "📒 진도 · 수업일지", "📊 성적", "💳 수납"])

    # ---------- 수강생 ----------
    with t1:
        st.caption("참여 회차 = 수업일지가 작성된 날 중 출석·지각한 횟수")
        stat = query("""SELECT s.name AS 이름, s.phone AS 연락처, e.start_date AS 등록일,
                   COUNT(a.attend_id) AS 출결기록,
                   SUM(CASE WHEN a.status IN ('출석','지각') THEN 1 ELSE 0 END) AS 참석,
                   SUM(CASE WHEN a.status = '결석' THEN 1 ELSE 0 END) AS 결석,
                   SUM(CASE WHEN a.status IN ('출석','지각')
                             AND a.class_date IN (SELECT l.class_date FROM CLASS_LOG l WHERE l.class_id = %s)
                            THEN 1 ELSE 0 END) AS 참여회차
            FROM ENROLLMENT e
            JOIN STUDENT s ON e.student_id = s.student_id
            LEFT JOIN ATTENDANCE a ON a.enroll_id = e.enroll_id
            WHERE e.class_id = %s AND e.status = '수강중'
            GROUP BY e.enroll_id, s.name, s.phone, e.start_date ORDER BY s.name""", (cid, cid))
        if not stat.empty:
            stat["출석률"] = stat.apply(lambda r: "-" if r["출결기록"] == 0 else f"{r['참석'] * 100 / r['출결기록']:.0f}%", axis=1)
            stat["개인 진도"] = stat["참여회차"].map(lambda v: f"{int(v or 0)} / {done_n}회")
            show(stat[["이름", "연락처", "등록일", "출석률", "결석", "개인 진도"]])
        else:
            st.info("수강 중인 원생이 없어요.")
        a, b = st.columns(2)
        with a:
            st.markdown("**이 수업에 원생 추가**")
            cand = students[(students["status"] == "재원") & ~students["student_id"].isin(roster["student_id"])]
            add = st.multiselect("추가할 원생", cand["student_id"].astype(int).tolist(),
                                 format_func=dict(zip(cand["student_id"].astype(int), cand["name"])).get, key="add_st")
            charge = st.checkbox("수강료 청구도 같이 만들기", True, key="add_charge")
            if st.button("추가", key="add_btn") and add:
                if transaction(lambda cur: [enroll_with_charge(cur, s_, [cid], dt.date.today(), charge) for s_ in add]):
                    done(f"{len(add)}명을 추가했어요.")
        with b:
            st.markdown("**수강 종료**")
            ends = st.multiselect("종료할 원생", roster["enroll_id"].astype(int).tolist(),
                                  format_func=dict(zip(roster["enroll_id"].astype(int), roster["name"])).get, key="end_st")
            if st.button("종료 처리", key="end_btn") and ends:
                if execute("UPDATE ENROLLMENT SET status = '종료', end_date = %s WHERE enroll_id = %s",
                           [(dt.date.today(), e) for e in ends]):
                    done(f"{len(ends)}명의 수강을 종료했어요.")

    # ---------- 출결 ----------
    with t2:
        day = st.date_input("수업일", dt.date.today(), key="att_day")
        if roster.empty:
            st.info("수강 중인 원생이 없어요.")
        else:
            saved = query("""SELECT a.enroll_id, a.status, a.note FROM ATTENDANCE a
                             JOIN ENROLLMENT e ON a.enroll_id = e.enroll_id
                             WHERE e.class_id = %s AND a.class_date = %s""", (cid, day))
            saved = {int(r.enroll_id): r for r in saved.itertuples()}
            if saved:
                st.caption("이 날짜의 출결이 이미 저장돼 있어요. 다시 저장하면 덮어써요.")
            with st.form(f"att_{cid}_{day}"):
                rows = []
                for r in roster.itertuples():
                    p = saved.get(int(r.enroll_id))
                    x, y = st.columns([3, 2])
                    s_ = x.radio(r.name, STATUS, horizontal=True, key=f"as{r.enroll_id}{day}",
                                 index=STATUS.index(p.status) if p is not None else 0)
                    n_ = y.text_input("사유", (p.note or "") if p is not None else "", key=f"an{r.enroll_id}{day}")
                    rows.append((int(r.enroll_id), s_, n_.strip() or None))
                if st.form_submit_button("출결 저장"):
                    def work(cur):
                        for e, s_, n_ in rows:
                            cur.execute("DELETE FROM ATTENDANCE WHERE enroll_id = %s AND class_date = %s", (e, day))
                            cur.execute("INSERT INTO ATTENDANCE (enroll_id, class_date, status, note) VALUES (%s, %s, %s, %s)",
                                        (e, day, s_, n_))
                    if transaction(work):
                        done(f"{day} 출결 {len(rows)}건을 저장했어요.")
        st.markdown("**출결 기록표**")
        hist = query("""SELECT s.name, a.class_date, a.status FROM ATTENDANCE a
                        JOIN ENROLLMENT e ON a.enroll_id = e.enroll_id JOIN STUDENT s ON e.student_id = s.student_id
                        WHERE e.class_id = %s AND e.status = '수강중'""", (cid,))
        if hist.empty:
            st.caption("아직 출결 기록이 없어요.")
        else:
            hist["class_date"] = hist["class_date"].astype(str).str[5:]
            mark = {"출석": "○", "지각": "△", "결석": "✕", "조퇴": "◐"}
            table = hist.assign(v=hist["status"].map(mark)).pivot_table(index="name", columns="class_date", values="v", aggfunc="first").fillna("")
            st.caption("○ 출석 · △ 지각 · ✕ 결석 · ◐ 조퇴")
            st.dataframe(table.rename_axis(index="원생", columns=None), use_container_width=True)

    # ---------- 진도 · 수업일지 ----------
    with t3:
        logs = query("SELECT log_id, session_no, class_date, content FROM CLASS_LOG WHERE class_id = %s ORDER BY session_no", (cid,))
        nxt = int(logs["session_no"].max()) + 1 if not logs.empty else 1
        a, b = st.columns(2)
        with a.form(f"newlog_{cid}", clear_on_submit=True):
            st.markdown(f"**{nxt}회차 수업일지 작성**")
            no = st.number_input("회차", min_value=1, value=nxt, step=1)
            d_ = st.date_input("수업일", dt.date.today())
            ct = st.text_area("수업 내용 *", placeholder="예: 이차함수 그래프의 평행이동")
            if st.form_submit_button("일지 저장"):
                if not ct.strip():
                    st.warning("수업 내용을 입력하세요.")
                elif execute("INSERT INTO CLASS_LOG (class_id, session_no, class_date, content) VALUES (%s, %s, %s, %s)",
                             [(cid, int(no), d_, ct.strip())]):
                    done(f"{int(no)}회차 일지를 저장했어요.")
        with b:
            st.markdown("**일지 수정 · 삭제**")
            if logs.empty:
                st.caption("작성된 일지가 없어요.")
            else:
                lid = pick("회차", logs.assign(l=logs["session_no"].astype(str) + "회차 · " + logs["content"]), "l", "log_id", f"edit_{cid}")
                cur_log = logs[logs["log_id"] == lid].iloc[0]
                with st.form(f"editlog_{lid}"):
                    d2 = st.date_input("수업일", pd.to_datetime(cur_log["class_date"]).date())
                    c2 = st.text_area("수업 내용", cur_log["content"])
                    x, y = st.columns(2)
                    if x.form_submit_button("수정"):
                        if execute("UPDATE CLASS_LOG SET class_date = %s, content = %s WHERE log_id = %s", [(d2, c2.strip(), lid)]):
                            done("일지를 수정했어요.")
                    if y.form_submit_button("삭제"):
                        if execute("DELETE FROM CLASS_LOG WHERE log_id = %s", [(lid,)]):
                            done("일지를 삭제했어요.")
        st.markdown("**진도표**")
        plan = pd.DataFrame({"회차": range(1, max(total, nxt - 1) + 1)})
        plan = plan.merge(logs.rename(columns={"session_no": "회차", "class_date": "수업일", "content": "수업 내용"})[["회차", "수업일", "수업 내용"]],
                          on="회차", how="left")
        plan.insert(1, "상태", plan["수업 내용"].map(lambda v: "✔ 완료" if pd.notna(v) else "예정"))
        show(plan.fillna(""), height=min(38 * (len(plan) + 1), 460))
        with st.expander(f"교육과정 총회차 변경 (현재 {total}회)"):
            st.caption(f"'{c['course_name']}' 과정을 쓰는 모든 수업에 함께 적용돼요.")
            new_total = st.number_input("새 총회차", min_value=1, value=total, step=1, key=f"tot_{cid}")
            if st.button("총회차 저장", key=f"totbtn_{cid}") and new_total != total:
                if execute("UPDATE COURSE SET total_sessions = %s WHERE course_id = %s", [(int(new_total), int(c["course_id"]))]):
                    done("총회차를 바꿨어요.")

    # ---------- 성적 ----------
    with t4:
        if roster.empty:
            st.info("수강 중인 원생이 없어요.")
        else:
            with st.form(f"score_{cid}", clear_on_submit=True):
                st.markdown("**성적 입력** (점수 0은 저장하지 않음)")
                x = st.columns(4)
                et = x[0].selectbox("시험구분", ["내신", "모의고사", "공인시험"])
                en = x[1].text_input("시험명 *", placeholder="예: 2학기 기말고사")
                sj = x[2].text_input("과목 *", placeholder="예: 수학")
                ed = x[3].date_input("시험일", dt.date.today())
                cols = st.columns(3)
                sc = {int(r.enroll_id): cols[i % 3].number_input(r.name, 0.0, 999.0, step=0.5, key=f"sc{r.enroll_id}")
                      for i, r in enumerate(roster.itertuples())}
                if st.form_submit_button("성적 저장"):
                    rows = [(e, et, en.strip(), sj.strip(), ed, v) for e, v in sc.items() if v > 0]
                    if not (en.strip() and sj.strip()):
                        st.warning("시험명과 과목을 입력하세요.")
                    elif not rows:
                        st.warning("점수를 한 명 이상 입력하세요.")
                    elif execute("INSERT INTO SCORE (enroll_id, exam_type, exam_name, subject, exam_date, score) VALUES (%s, %s, %s, %s, %s, %s)", rows):
                        done(f"{len(rows)}명의 성적을 저장했어요.")
        st.markdown("**시험별 반 평균**")
        show(query("""SELECT sc.exam_name AS 시험명, sc.subject AS 과목, MIN(sc.exam_date) AS 시험일,
                             COUNT(*) AS 응시, ROUND(AVG(sc.score), 1) AS 평균, MAX(sc.score) AS 최고, MIN(sc.score) AS 최저
                      FROM SCORE sc JOIN ENROLLMENT e ON sc.enroll_id = e.enroll_id
                      WHERE e.class_id = %s GROUP BY sc.exam_name, sc.subject ORDER BY 시험일 DESC""", (cid,)))
        st.markdown("**원생별 성적**")
        show(query("""SELECT s.name AS 원생, sc.exam_type AS 구분, sc.exam_name AS 시험명, sc.subject AS 과목,
                             sc.exam_date AS 시험일, sc.score AS 점수
                      FROM SCORE sc JOIN ENROLLMENT e ON sc.enroll_id = e.enroll_id JOIN STUDENT s ON e.student_id = s.student_id
                      WHERE e.class_id = %s ORDER BY sc.exam_date DESC, s.name""", (cid,)))

    # ---------- 수납 ----------
    with t5:
        pays = query("""SELECT p.payment_id, s.name AS 원생, p.item AS 항목, p.amount AS 금액, p.status AS 상태
                        FROM PAYMENT p JOIN ENROLLMENT e ON p.enroll_id = e.enroll_id JOIN STUDENT s ON p.student_id = s.student_id
                        WHERE e.class_id = %s ORDER BY p.status DESC, s.name""", (cid,))
        unpaid = pays[pays["상태"] == "미납"]
        st.metric("이 수업 미납", f"{len(unpaid)}건 · {won(unpaid['금액'].sum() if not unpaid.empty else 0)}")
        a, b = st.columns(2)
        with a:
            st.markdown("**완납 처리**")
            sel = st.multiselect("납부한 항목", unpaid["payment_id"].astype(int).tolist(),
                                 format_func=dict(zip(unpaid["payment_id"].astype(int), unpaid["원생"] + " · " + unpaid["금액"].map(won))).get,
                                 key=f"pay_{cid}")
            if st.button("완납으로 변경", key=f"paybtn_{cid}") and sel:
                if execute("UPDATE PAYMENT SET status = '완납' WHERE payment_id = %s", [(p,) for p in sel]):
                    done(f"{len(sel)}건을 완납 처리했어요.")
        with b:
            st.markdown("**수강료 일괄 청구**")
            st.caption(f"수강 중인 {len(roster)}명에게 {won(c['fee'])}씩 청구해요. 매달 한 번만 누르세요.")
            ok = st.checkbox("확인했어요", key=f"bill_ok_{cid}")
            if st.button("일괄 청구", key=f"bill_{cid}", disabled=not ok or roster.empty):
                if execute("INSERT INTO PAYMENT (student_id, enroll_id, item, amount, status) VALUES (%s, %s, '수강료', %s, '미납')",
                           [(int(r.student_id), int(r.enroll_id), int(c["fee"])) for r in roster.itertuples()]):
                    done(f"{len(roster)}명에게 수강료를 청구했어요.")
        show(pays.drop(columns=["payment_id"]).assign(금액=pays["금액"].map(won)))

# =====================================================
# 👦 원생 관리
# =====================================================
elif menu == "👦 원생 관리":
    st.title("👦 원생 관리")
    t1, t2, t3 = st.tabs(["신규 등록", "상태 변경", "정보 수정"])
    with t1:
        with st.form("new_st", clear_on_submit=True):
            x = st.columns(3)
            nm = x[0].text_input("이름 *")
            ph = x[1].text_input("연락처", placeholder="없으면 비워두기")
            rd = x[2].date_input("등록일", dt.date.today())
            pk = st.multiselect("수강할 수업 (선택)", list(class_lbl), format_func=class_lbl.get)
            ch = st.checkbox("선택한 수업의 수강료 청구도 같이 만들기", True)
            if st.form_submit_button("등록"):
                if not nm.strip():
                    st.warning("이름은 꼭 입력하세요.")
                else:
                    def work(cur):
                        cur.execute("INSERT INTO STUDENT (academy_id, name, phone, reg_date, status) VALUES (%s, %s, %s, %s, '재원')",
                                    (aid, nm.strip(), ph.strip() or None, rd))
                        enroll_with_charge(cur, cur.lastrowid, pk, rd, ch)
                    if transaction(work):
                        done(f"{nm} 원생을 등록했어요." + (f" (수업 {len(pk)}개)" if pk else ""))
    with t2:
        with st.form("st_status"):
            sid = pick("원생", students.assign(l=students["name"] + " (" + students["status"] + ")"), "l", "student_id", "stat_s")
            new = st.radio("바꿀 상태", ["재원", "휴원", "퇴원"], horizontal=True)
            close = st.checkbox("휴원·퇴원이면 수강 중인 수업도 오늘 날짜로 종료", True)
            if st.form_submit_button("변경") and sid:
                def work(cur):
                    cur.execute("UPDATE STUDENT SET status = %s WHERE student_id = %s", (new, sid))
                    if new != "재원" and close:
                        cur.execute("UPDATE ENROLLMENT SET status = '종료', end_date = %s WHERE student_id = %s AND status = '수강중'",
                                    (dt.date.today(), sid))
                if transaction(work):
                    done(f"'{new}'(으)로 변경했어요.")
    with t3:
        sid = pick("원생", students, "name", "student_id", "edit_s")
        if sid:
            r = students[students["student_id"] == sid].iloc[0]
            with st.form(f"edit_st_{sid}"):
                nm = st.text_input("이름", r["name"])
                ph = st.text_input("연락처", r["phone"] or "")
                if st.form_submit_button("저장"):
                    if execute("UPDATE STUDENT SET name = %s, phone = %s WHERE student_id = %s", [(nm.strip(), ph.strip() or None, sid)]):
                        done("정보를 수정했어요.")
    st.subheader("원생 목록")
    x = st.columns([1, 2])
    flt = x[0].selectbox("상태", ["전체", "재원", "휴원", "퇴원"])
    kw = x[1].text_input("이름 검색")
    lst = students.copy()
    now = active.groupby("student_id")["class_name"].apply(", ".join)
    lst["수강 중인 수업"] = lst["student_id"].map(now).fillna("-")
    if flt != "전체":
        lst = lst[lst["status"] == flt]
    if kw:
        lst = lst[lst["name"].str.contains(kw)]
    show(lst.rename(columns={"student_id": "원생ID", "name": "이름", "phone": "연락처", "status": "상태"}))

# =====================================================
# 💳 수납 관리 (학원 전체)
# =====================================================
elif menu == "💳 수납 관리":
    st.title("💳 수납 관리")
    pays = query("""SELECT p.payment_id, s.name AS 원생, s.phone AS 연락처, p.item AS 항목,
                           IFNULL(c.class_name, '-') AS 수업, p.amount AS 금액, p.status AS 상태
                    FROM PAYMENT p JOIN STUDENT s ON p.student_id = s.student_id
                    LEFT JOIN ENROLLMENT e ON p.enroll_id = e.enroll_id LEFT JOIN CLASS c ON e.class_id = c.class_id
                    WHERE s.academy_id = %s ORDER BY p.status DESC, s.name""", (aid,))
    unpaid = pays[pays["상태"] == "미납"]
    m = st.columns(3)
    m[0].metric("미납 건수", f"{len(unpaid)}건")
    m[1].metric("미납 합계", won(unpaid["금액"].sum() if not unpaid.empty else 0))
    m[2].metric("완납 합계", won(pays.loc[pays["상태"] == "완납", "금액"].sum() if not pays.empty else 0))
    a, b = st.columns(2)
    with a:
        st.markdown("**청구 추가** (교재비 등)")
        sid = pick("원생", students, "name", "student_id", "pay_s")
        item = st.selectbox("항목", ["교재비", "수강료", "기타"])
        mine = active[active["student_id"] == sid] if sid else active.iloc[0:0]
        opts = [None] + mine["enroll_id"].astype(int).tolist()
        lbl = {None: "(수업과 관계없음)", **dict(zip(mine["enroll_id"].astype(int), mine["class_name"]))}
        eid = st.selectbox("관련 수업", opts, format_func=lbl.get)
        amt = st.number_input("금액(원)", min_value=0, step=1000)
        if st.button("청구 등록") and sid:
            if amt <= 0:
                st.warning("금액을 입력하세요.")
            elif execute("INSERT INTO PAYMENT (student_id, enroll_id, item, amount, status) VALUES (%s, %s, %s, %s, '미납')",
                         [(sid, eid, item, int(amt))]):
                done("청구를 등록했어요.")
    with b:
        st.markdown("**완납 처리**")
        sel = st.multiselect("납부한 항목", unpaid["payment_id"].astype(int).tolist(),
                             format_func=dict(zip(unpaid["payment_id"].astype(int),
                                                  unpaid["원생"] + " · " + unpaid["항목"] + " · " + unpaid["금액"].map(won))).get)
        if st.button("완납으로 변경") and sel:
            if execute("UPDATE PAYMENT SET status = '완납' WHERE payment_id = %s", [(p,) for p in sel]):
                done(f"{len(sel)}건을 완납 처리했어요.")
    only = st.toggle("미납만 보기", True)
    view = unpaid if only else pays
    show(view.drop(columns=["payment_id"]).assign(금액=view["금액"].map(won)))

# =====================================================
# ⚙️ 기초 정보: 강사 · 교육과정 · 수업
# =====================================================
elif menu == "⚙️ 기초 정보":
    st.title("⚙️ 기초 정보")
    teachers = query("SELECT teacher_id, name, subject FROM TEACHER WHERE academy_id = %s ORDER BY teacher_id", (aid,))
    courses = query("SELECT course_id, course_name, textbook, total_sessions FROM COURSE WHERE academy_id = %s ORDER BY course_id", (aid,))
    t1, t2, t3 = st.tabs(["① 강사", "② 교육과정", "③ 수업 개설 · 수정"])
    with t1:
        with st.form("new_t", clear_on_submit=True):
            x = st.columns(2)
            n_ = x[0].text_input("이름 *")
            s_ = x[1].text_input("담당과목 *")
            if st.form_submit_button("강사 등록"):
                if n_.strip() and s_.strip() and execute("INSERT INTO TEACHER (academy_id, name, subject) VALUES (%s, %s, %s)",
                                                         [(aid, n_.strip(), s_.strip())]):
                    done(f"{n_} 강사를 등록했어요.")
        show(teachers.rename(columns={"teacher_id": "강사ID", "name": "이름", "subject": "담당과목"}))
    with t2:
        with st.form("new_c", clear_on_submit=True):
            x = st.columns(3)
            n_ = x[0].text_input("과정명 *")
            b_ = x[1].text_input("교재명")
            tt = x[2].number_input("총회차", min_value=1, value=12)
            if st.form_submit_button("과정 등록"):
                if n_.strip() and execute("INSERT INTO COURSE (academy_id, course_name, textbook, total_sessions) VALUES (%s, %s, %s, %s)",
                                          [(aid, n_.strip(), b_.strip() or None, int(tt))]):
                    done(f"'{n_}' 과정을 등록했어요.")
        show(courses.rename(columns={"course_id": "과정ID", "course_name": "과정명", "textbook": "교재", "total_sessions": "총회차"}))
    with t3:
        tl = dict(zip(teachers["teacher_id"].astype(int), teachers["name"] + " (" + teachers["subject"] + ")"))
        cl = dict(zip(courses["course_id"].astype(int), courses["course_name"]))
        mode = st.radio("작업", ["새 수업 개설", "기존 수업 수정"], horizontal=True)
        base = None
        if mode == "기존 수업 수정":
            ecid = pick("수정할 수업", classes, "class_name", "class_id", "edit_cls")
            base = classes[classes["class_id"] == ecid].iloc[0] if ecid else None
        if tl and cl and (mode == "새 수업 개설" or base is not None):
            with st.form(f"cls_{mode}_{'' if base is None else base['class_id']}", clear_on_submit=(base is None)):
                n_ = st.text_input("수업명 *", "" if base is None else base["class_name"])
                x = st.columns(2)
                tids, cids = list(tl), list(cl)
                t_ = x[0].selectbox("담당 강사", tids, format_func=tl.get,
                                    index=0 if base is None else tids.index(int(base["teacher_id"])))
                c_ = x[1].selectbox("교육과정", cids, format_func=cl.get,
                                    index=0 if base is None else cids.index(int(base["course_id"])))
                sc_ = st.text_input("요일/시간 *", "" if base is None else base["schedule"], placeholder="예: 월/수 18:00~20:00")
                fe_ = st.number_input("월 수강료(원)", min_value=0, step=10000, value=250000 if base is None else int(base["fee"]))
                if st.form_submit_button("저장"):
                    if not (n_.strip() and sc_.strip()):
                        st.warning("수업명과 요일/시간을 입력하세요.")
                    elif base is None:
                        if execute("INSERT INTO CLASS (class_name, teacher_id, course_id, schedule, fee) VALUES (%s, %s, %s, %s, %s)",
                                   [(n_.strip(), t_, c_, sc_.strip(), int(fe_))]):
                            done(f"'{n_}' 수업을 개설했어요.")
                    elif execute("UPDATE CLASS SET class_name = %s, teacher_id = %s, course_id = %s, schedule = %s, fee = %s WHERE class_id = %s",
                                 [(n_.strip(), t_, c_, sc_.strip(), int(fe_), int(base["class_id"]))]):
                        done("수업 정보를 수정했어요.")
        elif not (tl and cl):
            st.info("강사와 교육과정을 먼저 등록하세요.")
        show(classes[["class_name", "teacher", "course_name", "schedule", "fee"]].rename(
            columns={"class_name": "수업명", "teacher": "강사", "course_name": "교육과정", "schedule": "요일/시간", "fee": "수강료"}))

# =====================================================
# 🏢 학원 등록
# =====================================================
elif menu == "🏢 학원 등록":
    st.title("🏢 학원 등록")
    with st.form("new_acad", clear_on_submit=True):
        n_ = st.text_input("학원명 *")
        x = st.columns(2)
        f_ = x[0].selectbox("분야", ["교과", "예체능", "어학", "기타"])
        r_ = x[1].text_input("지역 *", "서울 동작구")
        ad = st.text_input("주소 *")
        ph = st.text_input("대표번호 *")
        it = st.text_area("소개")
        if st.form_submit_button("등록"):
            if not all(v.strip() for v in (n_, r_, ad, ph)):
                st.warning("* 항목을 모두 입력하세요.")
            elif execute("INSERT INTO ACADEMY (academy_name, field, region, address, phone, intro) VALUES (%s, %s, %s, %s, %s, %s)",
                         [(n_.strip(), f_, r_.strip(), ad.strip(), ph.strip(), it.strip() or None)]):
                done(f"'{n_}'을(를) 등록했어요. 왼쪽 위에서 학원을 선택하세요.")
    show(query("SELECT academy_name AS 학원명, field AS 분야, region AS 지역, phone AS 대표번호 FROM ACADEMY"))
