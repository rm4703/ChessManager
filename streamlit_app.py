"""Boardroom Chess on Streamlit Community Cloud. Run with streamlit run streamlit_app.py."""
import csv
import io
import os
from datetime import date

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from boardroom_cloud import Store, engine

st.set_page_config(page_title="Boardroom Chess", page_icon="🏆", layout="centered")

FORMATS = ["Round robin", "Club Swiss", "Swiss import"]
DEMO = {
    name: {"userId": "demo-" + name, "email": name.lower() + "@boardroom.local", "name": name}
    for name in ("Mira", "Sam", "Imani", "Asha", "Mateo")
}


@st.cache_resource(show_spinner=False)
def live_store(_url, config_key):
    return Store(_url)


def storage():
    try:
        url = st.secrets.get("DATABASE_URL") or os.environ.get("DATABASE_URL")
    except StreamlitSecretNotFoundError:
        url = os.environ.get("DATABASE_URL")
    if url:
        import hashlib
        return live_store(url, hashlib.sha256(url.encode()).hexdigest()), False
    if "rehearsal" not in st.session_state:
        store = Store()
        admin = DEMO["Mira"]
        eid = store.create(admin, dict(name="Friday Club Cup", date=str(date.today()),
            venue="Club Hall", time="10 + 5", format="Round robin"))
        for name, role in [("Sam", "Organizer"), ("Imani", "Arbiter")]:
            store.change(eid, store.read(eid)["version"], admin,
                         dict(type="staff", email=DEMO[name]["email"], role=role))
        st.session_state.rehearsal = store
    return st.session_state.rehearsal, True


def account(store, rehearsal):
    if rehearsal:
        names = {"Mira": "Mira · administrator", "Sam": "Sam · organizer", "Imani": "Imani · arbiter",
                 "Asha": "Asha · player", "Mateo": "Mateo · player", "Spectator": "Spectator"}
        selected = st.sidebar.selectbox("Rehearse as", list(names), format_func=names.get)
        return DEMO.get(selected)
    user = st.session_state.get("account_user")
    if user:
        st.sidebar.write("Signed in as **" + user["name"] + "**")
        st.sidebar.caption("Your staff assignment ID")
        st.sidebar.code(user["email"])
        if st.sidebar.button("Sign out"):
            del st.session_state.account_user
            st.rerun()
        return user
    st.sidebar.subheader("Player account")
    mode = st.sidebar.radio("Account action", ["Sign in", "Create account"], horizontal=True)
    register = mode == "Create account"
    with st.sidebar.form("signup" if register else "signin"):
        name = st.text_input("Username", autocomplete="username")
        password = st.text_input("Password", type="password",
                                 autocomplete="new-password" if register else "current-password")
        if register:
            confirmation = st.text_input("Confirm password", type="password", autocomplete="new-password")
            st.caption("Use a 3–32 character username and a password of at least 12 characters.")
        if st.form_submit_button(mode):
            if register and not confirmation:
                st.error("Enter your password again to confirm it.")
            elif register and confirmation != password:
                st.error("Passwords do not match. Re-enter the confirmation.")
            else:
                try:
                    st.session_state.account_user = store.account(name, password, register)
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.rerun()
    return None


def select_event(store, user):
    rows = store.list_events()
    current = st.query_params.get("event")
    if current:
        if st.sidebar.button("All tournaments"):
            del st.query_params["event"]
            st.rerun()
        return current
    st.title("Tournament desk")
    for eid, name, day in rows:
        if st.button(f"{name} · {day}", key="open-" + eid, use_container_width=True):
            st.query_params["event"] = eid
            st.rerun()
    if not rows:
        st.info("No tournaments yet.")
    if user:
        with st.expander("New tournament", expanded=not rows):
            with st.form("create-event"):
                name = st.text_input("Tournament name")
                venue = st.text_input("Venue")
                day = st.date_input("Event date")
                time_control = st.text_input("Time control", "15 + 10")
                fmt = st.selectbox("Format", FORMATS)
                rounds = st.number_input("Swiss rounds (round robin uses field size)", 1, 30, 5)
                automatic = st.checkbox("Automatically publish rounds for round robin or Club Swiss", True)
                if st.form_submit_button("Create tournament"):
                    eid = store.create(user, dict(name=name, venue=venue, date=str(day), time=time_control,
                                                  format=fmt, limit=rounds, autoPair=automatic))
                    st.query_params["event"] = eid
                    st.rerun()
    else:
        st.caption("Sign in to create a tournament or register as a player.")
    st.stop()


def event_screen(store, eid, user, demo):
    ev = engine("view", user, store.read(eid))
    role = ev["role"]
    arb = role in ("Arbiter", "Administrator")
    org = role in ("Organizer", "Administrator")
    pre = ev["status"] == "Registration"
    finished = ev["status"] == "Finished"
    players = ev["players"]
    names = {p["id"]: p["name"] for p in players}
    rounds = ev["rounds"]
    last = rounds[-1] if rounds else None
    mine = ev["mine"]
    prefix = f"{eid}-{ev['version']}-{role}-{mine}"

    def change(kind, **fields):
        store.change(eid, ev["version"], user, {"type": kind, **fields})
        st.rerun()

    st.caption("BOARDROOM CHESS  /  " + role.upper())
    st.title(ev["name"])
    st.caption(" · ".join([ev["venue"], ev["date"], ev["format"], ev["time"], ev["status"]]))
    if ev.get("pairingIssue") and arb:
        st.warning(ev["pairingIssue"])
    if not demo:
        st.caption("Tournament and registration link")
        st.code(st.context.url.split("?")[0].split("#")[0] + "?event=" + eid)
    if pre and mine is None and user:
        with st.expander("Register to play", expanded=not (arb or org)):
            with st.form(prefix + "-join"):
                player_name = st.text_input("Player name", value=user["name"])
                ready = st.checkbox("I am at the venue and ready to play")
                if st.form_submit_button("Register"):
                    change("register", **{"self": True, "name": player_name, "checkIn": ready})
    elif pre and not user:
        st.info("Sign in or create a player account in the sidebar to register.")
    if mine:
        own = next(p for p in players if p["id"] == mine)
        if pre and not own["checked"]:
            if st.button("Check in for round one", key=prefix + "-me"):
                change("attendance", player=mine)
        elif pre:
            st.success("You are checked in.")
        if last and last["state"] == "Published":
            for i, g in enumerate(last["games"], 1):
                if mine in (g["w"], g["b"]):
                    if g["b"]:
                        white = g["w"] == mine
                        st.info(f"My board · Round {last['n']} · Board {i} · "
                                f"{'White' if white else 'Black'} vs {names[g['b'] if white else g['w']]}")
                    else:
                        st.info(f"Round {last['n']} · {g['result']}")
    pairing_tab, player_tab, ranking_tab, details_tab = st.tabs(["Pairings", "Players", "Standings", "Event details"])
    with pairing_tab:
        if st.button("Refresh boards", key="refresh-" + eid):
            st.rerun()
        if rounds:
            n = st.selectbox("Round", list(range(len(rounds), 0, -1)), format_func=lambda k: f"Round {k}",
                             key=f"round-{eid}-{len(rounds)}")
            round_ = rounds[n - 1]
            state = round_["state"]
            st.caption(" · ".join(filter(None, [state, round_.get("start")])))
            st.table([{"Board": str(i) if g["b"] else "-", "White": names[g["w"]],
                       "Black": names.get(g["b"], "Unpaired"), "Result": g["result"] or "Pending"}
                      for i, g in enumerate(round_["games"], 1)])
            eligible = [i for i, g in enumerate(round_["games"]) if g["b"] and
                        ((arb and state in ("Published", "Closed")) or
                         (mine in (g["w"], g["b"]) and state == "Published" and not g["result"]))]
            if eligible:
                key = f"{prefix}-{n}"
                index = st.selectbox("Result entry board", eligible, key=key + "-board",
                                     format_func=lambda i: f"{i+1}. {names[round_['games'][i]['w']]} vs {names[round_['games'][i]['b']]}")
                game = round_["games"][index]
                for pid, result in game["reports"].items():
                    st.write(f"{names[int(pid)]} reported {result}")
                with st.form(key + "-score-" + str(index)):
                    choices = ev["results"] if arb else [s for s in ev["results"] if "F" not in s]
                    score = st.selectbox("Result (White first)", choices, index=None)
                    reason = st.text_input("Reason for correction") if game["result"] else ""
                    if st.form_submit_button("Confirm result" if arb else "Report result"):
                        if not score:
                            raise ValueError("Choose a result.")
                        change("amend" if state=="Closed" else "result" if arb else "report",
                               round=n, board=index, result=score, reason=reason)
        else:
            st.write("The first round will appear when pairings are published.")
        if arb and not finished:
            if not last or last["state"] == "Closed":
                with st.form(prefix + "-pair"):
                    start = st.text_input("Round start at venue (optional)")
                    pairs = st.text_area("White ID,Black ID per line. Use 0 for a bye.") if ev["format"] == "Swiss import" else ""
                    if st.form_submit_button("Pair and publish" if ev["autoPair"] else "Generate draft"):
                        change("start" if ev["autoPair"] else "draft", start=start, pairs=pairs)
            elif last["state"] == "Draft":
                if st.button("Publish pairings", key=prefix+"-publish"):
                    change("publish")
                if st.button("Discard draft", key=prefix+"-discard"):
                    change("discard")
            elif not ev["autoPair"] and st.button("Close round", key=prefix+"-close"):
                change("close")
    with player_tab:
        if players:
            st.table([{"ID": p["id"], "Name": p["name"], "Attendance": "Withdrawn" if p["withdrawn"]
                      else "Checked in" if p["checked"] else "Registered"} for p in players])
        if org and pre:
            with st.form(prefix + "-walkin"):
                name = st.text_input("Walk-in player name")
                if st.form_submit_button("Add player"):
                    change("register", name=name, **{"self": False})
        between = not finished and ev["format"] != "Round robin" and last and last["state"] == "Closed"
        editable = [p for p in players if (org or arb or p["id"] == mine) and (pre or between and p["checked"])]
        if editable:
            pid = st.selectbox("Update attendance", [p["id"] for p in editable], format_func=names.get, key=prefix+"-roster")
            p = next(p for p in editable if p["id"] == pid)
            label = ("Undo check-in" if p["checked"] else "Check in") if pre else ("Return to field" if p["withdrawn"] else "Withdraw")
            if st.button(label, key=prefix+"-attendance-"+str(pid)):
                change("attendance", player=pid)
    with ranking_tab:
        st.subheader("Final standings" if finished else "Provisional standings")
        st.caption("Ranked by points, then wins in played games. Remaining ties share a rank.")
        ranked = [{"Rank": p["rank"], "Player": p["name"], "Points": p["points"], "Wins": p["wins"],
                   "Played": p["played"]} for p in ev["standings"]]
        if ranked:
            st.table(ranked)
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=list(ranked[0]))
            writer.writeheader()
            for row in ranked:
                name = row["Player"]
                writer.writerow({**row, "Player": "'"+name if name.startswith(("=", "+", "-", "@")) else name})
            st.download_button("Download standings CSV", buf.getvalue(), "standings.csv", "text/csv")
    with details_tab:
        st.write("**Format**", ev["format"])
        st.write("**Rounds**", "Determined by checked-in field" if pre and ev["format"] == "Round robin" else ev["limit"])
        st.write("**Round progression**", "Automatic" if ev["autoPair"] else "Arbiter review")
        if arb and not finished and ev["format"] != "Swiss import" and (not last or last["state"] != "Draft"):
            if st.button("Switch to arbiter review" if ev["autoPair"] else "Enable automatic pairing", key=prefix+"-mode"):
                change("mode", enabled=not ev["autoPair"])
        if role == "Administrator":
            st.subheader("Event staff")
            for person in ev["staff"]:
                st.text(person["email"] + " · " + person["role"])
            with st.form(prefix + "-staff"):
                staff_id = st.text_input("Staff assignment ID")
                assignment = st.selectbox("Event role", ["Organizer", "Arbiter", "Remove"])
                if st.form_submit_button("Save staff assignment"):
                    change("staff", email=staff_id, role=assignment)
        if arb and ev["audit"]:
            with st.expander("Recent changes"):
                st.table([{"When": a["at"], "Account": a["actor"], "Change": a["detail"]} for a in reversed(ev["audit"])])


def main():
    store, demo = storage()
    if demo:
        st.info("Private rehearsal · Your changes last for this browser session. Configure DATABASE_URL for a shared tournament.")
    user = account(store, demo)
    if demo and user:
        st.sidebar.caption("Rehearsal staff ID: " + user["email"])
    event_screen(store, select_event(store, user), user, demo)


try:
    main()
except ValueError as error:
    st.error(str(error))
