"""Boardroom Chess on Streamlit Community Cloud. Run with streamlit run streamlit_app.py."""
import csv
import base64
import io
import os
from datetime import date
from html import escape
from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from boardroom_cloud import ASSIGNABLE_ROLES, COUNTRIES, GENDERS, PHOTO_LIMIT_MB, Store

st.set_page_config(page_title="Boardroom Chess", page_icon=str(Path(__file__).with_name("public") / "cie-tab-icon.png"),
                   layout="centered")

FORMATS = ["Round robin", "Club Swiss", "Swiss import"]
ROLE_DESCRIPTIONS = {
    "Player": "Registers, checks in and reports results for their own games.",
    "Organizer": "Manages player entries and attendance across tournaments.",
    "Judge": "Submits board results for an arbiter or administrator to confirm.",
    "Arbiter": "Publishes pairings and confirms or corrects results across tournaments.",
    "Administrator": "Manages tournaments, pairings, rosters and event staff across the site.",
}
ROLE_NAMES = {"Organizer": "Registration desk", "Arbiter": "Chief arbiter"}


def country_label(code):
    if code not in COUNTRIES:
        return ""
    flag = "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in code)
    return f"{flag} {COUNTRIES[code]}"


def flag_styles():
    # The flag-only font supplies regional indicator pairs on Windows.
    st.html("""<style>
      @font-face {font-family:CountryFlags; font-display:swap;
        src:url("https://cdn.jsdelivr.net/npm/country-flag-emoji-polyfill@0.1.8/dist/TwemojiCountryFlags.woff2") format("woff2");
        unicode-range:U+1F1E6-1F1FF;}
      .st-key-registration_country [data-baseweb="select"] *,
      [role="listbox"] [role="option"], [role="listbox"] [role="option"] *,
      .st-key-profile_country p {font-family:CountryFlags,var(--st-font, sans-serif);}
    </style>""")


@st.cache_data(show_spinner=False)
def board_photo():
    photo = Path(__file__).parent / "public" / "chess-hero.webp"
    return base64.b64encode(photo.read_bytes()).decode("ascii")


def page_heading(title, detail):
    st.html(f"""
    <style>
      .boardroom-cover {{position:relative;overflow:hidden;isolation:isolate;border-radius:16px;
        background:#17342c;color:white;padding:clamp(1.4rem,5vw,3.2rem);margin:0 0 .7rem;}}
      .boardroom-cover img {{position:absolute;right:0;top:0;height:100%;width:63%;
        object-fit:cover;object-position:60% 50%;z-index:-2;}}
      .boardroom-cover::before {{content:"";position:absolute;inset:0;z-index:-1;
        background:linear-gradient(90deg,#17342c 24%,rgba(23,52,44,.90) 48%,rgba(23,52,44,.28));}}
      .boardroom-cover h1 {{color:white;font-family:Georgia,serif;letter-spacing:-.035em;
        line-height:1.12;font-size:clamp(2.1rem,5vw,3.75rem);padding:0;max-width:78%;overflow-wrap:anywhere;}}
      .boardroom-cover p {{color:#f5f4e9;font-size:.96rem;line-height:1.5;margin:.7rem 0 0;max-width:70%;}}
      @media(max-width:600px) {{.boardroom-cover p,.boardroom-cover h1 {{max-width:95%;}}
        .boardroom-cover::before {{background:linear-gradient(90deg,#17342c 15%,rgba(23,52,44,.78));}}}}
    </style>
    <header class="boardroom-cover"><img alt="" src="data:image/webp;base64,{board_photo()}">
    <h1>{escape(title)}</h1><p>{escape(detail)}</p></header>""")
DEMO = {
    name: {"userId": "demo-" + name, "email": name.lower() + "@boardroom.local", "name": name}
    for name in ("Mira", "Sam", "Imani", "Asha", "Mateo")
}
DEMO_STAFF_IDS = {person["email"]: f"S{i:04d}" for i, person in enumerate(DEMO.values(), 1)}


@st.cache_resource(show_spinner=False)
def initialize_live_schema(_store, config_key):
    # Cache the schema check, not an instance of a class that may change on deploy.
    _store.ensure_schema()
    return True


def storage():
    try:
        url = st.secrets.get("DATABASE_URL") or os.environ.get("DATABASE_URL")
    except StreamlitSecretNotFoundError:
        url = os.environ.get("DATABASE_URL")
    if url:
        import hashlib
        store = Store(url, initialize=False)
        initialize_live_schema(store, hashlib.sha256(url.encode()).hexdigest())
        return store, False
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
    st.sidebar.markdown("### ♞ Boardroom Chess")
    if rehearsal:
        names = {"Mira": "Mira · administrator", "Sam": "Sam · organizer", "Imani": "Imani · arbiter",
                 "Asha": "Asha · player", "Mateo": "Mateo · player", "Spectator": "Spectator"}
        selected = st.sidebar.selectbox("Rehearse as", list(names), format_func=names.get)
        return DEMO.get(selected)
    user = st.session_state.get("account_user")
    if user:
        user = {**user, "siteRole": store.site_role(user)}
        if user["siteRole"] is None:
            del st.session_state.account_user
            st.rerun()
        photo = store.profile_photo(user)
        if photo:
            st.sidebar.image(photo, width=64)
        st.sidebar.text(user.get("fullName") or user["name"])
        if user.get("country"):
            flag_styles()
            with st.sidebar.container(key="profile_country"):
                st.caption(country_label(user["country"]))
        st.sidebar.caption(ROLE_NAMES.get(user["siteRole"], user["siteRole"]))
        if st.sidebar.button("Change profile picture" if photo else "Add profile picture"):
            edit_profile_picture(store)
        if st.session_state.pop("picture_saved", False):
            st.sidebar.success("Profile picture saved.")
        if st.sidebar.button("Edit mobile number"):
            edit_mobile(store, user)
        if st.session_state.pop("mobile_saved", False):
            st.sidebar.success("Mobile number saved.")
        with st.sidebar.expander("Staff assignment ID"):
            st.code(store.staff_ids([user["email"]])[user["email"]])
        if st.sidebar.button("Sign out"):
            del st.session_state.account_user
            st.rerun()
        return user
    if st.sidebar.button("Sign in", key="sidebar-login", use_container_width=True):
        account_form(store, False)
    if st.sidebar.button("Create account", key="sidebar-signup", use_container_width=True):
        account_form(store, True)
    return None


def picture_uploader(label):
    return st.file_uploader(label, type=["jpg", "jpeg", "png", "webp"], max_upload_size=PHOTO_LIMIT_MB,
                            help="Your photo will be cropped to a 128 × 128 pixel thumbnail.")


def mobile_input(value="", label="Mobile number"):
    return st.text_input(label, value=value, placeholder="+86 138 0000 0000", autocomplete="tel", max_chars=35,
                         help="Include the country calling code. Tournament staff can call about a missed check-in.")


@st.dialog("Edit mobile number")
def edit_mobile(store, user):
    with st.form("edit-mobile"):
        number = mobile_input(store.own_mobile(user))
        if st.form_submit_button("Save mobile number", type="primary"):
            try:
                store.save_mobile(user, number)
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state.mobile_saved = True
                st.rerun()


@st.dialog("Profile picture")
def edit_profile_picture(store):
    with st.form("edit-profile-picture"):
        upload = picture_uploader("Choose a picture")
        if st.form_submit_button("Save picture", type="primary"):
            user = st.session_state.get("account_user")
            try:
                store.save_profile_photo(user, upload.getvalue() if upload is not None else None)
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state.account_user = {**user, "hasPhoto": True}
                st.session_state.picture_saved = True
                st.rerun()


@st.dialog("Player account")
def account_form(store, register):
    mode = "Create account" if register else "Sign in"
    st.subheader(mode)
    if register:
        flag_styles()
    with st.form("signup" if register else "signin"):
        if register:
            full_name = st.text_input("Full name", max_chars=70, autocomplete="name")
            country = st.selectbox("Country", list(COUNTRIES), format_func=country_label,
                                   index=None, placeholder="Select your country", key="registration_country")
            mobile = mobile_input()
            st.caption("Tournament staff can use this number to call you if you miss check-in.")
            gender = st.radio("Gender (optional)", GENDERS, index=None, horizontal=True)
        name = st.text_input("Username", autocomplete="username")
        password = st.text_input("Password", type="password",
                                 autocomplete="new-password" if register else "current-password")
        if register:
            confirmation = st.text_input("Confirm password", type="password", autocomplete="new-password")
            st.caption("Use a 3–32 character username and a password of at least 12 characters.")
            photo = picture_uploader("Profile picture (optional)")
        if st.form_submit_button(mode, type="primary", use_container_width=True):
            if register and not confirmation:
                st.error("Enter your password again to confirm it.")
            elif register and confirmation != password:
                st.error("Passwords do not match. Re-enter the confirmation.")
            else:
                try:
                    profile = dict(full_name=full_name, country=country, gender=gender, mobile=mobile,
                                   photo=photo.getvalue() if photo is not None else None) if register else {}
                    st.session_state.account_user = store.account(name, password, register, **profile)
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.rerun()


def open_member_directory():
    st.session_state.workspace = "User management"


def manage_users(store, user):
    page_heading("User management", "View registered members and manage their tournament permissions.")
    rows = store.directory(user)
    st.subheader(f"Registered members ({len(rows)})")
    query = st.text_input("Search members", placeholder="Full name, username or staff ID").strip().casefold()
    members = []
    for _, login, role, name, country, gender, number in rows:
        staff_id = f"S{number:04d}"
        if any(query in value.casefold() for value in (name or "", login, staff_id)):
            members.append({"Full name": name, "Username": login, "Site role": ROLE_NAMES.get(role, role),
                            "Staff ID": staff_id, "Country": country_label(country), "Gender": gender})
    if members:
        if query:
            st.caption(f"Showing {len(members)} of {len(rows)} members")
        st.dataframe(members, hide_index=True, use_container_width=True)
    else:
        st.info("No members match your search.")
    editable = {uid: (login, role) for uid, login, role, *_ in rows if role != "Superadmin"}
    if not editable:
        st.info("New accounts will appear here after registration.")
        return
    st.subheader("Assign a role")
    uid = st.selectbox("Registered user", list(editable), format_func=lambda uid: editable[uid][0])
    login, current = editable[uid]
    role = st.selectbox("Site role", ASSIGNABLE_ROLES, index=ASSIGNABLE_ROLES.index(current),
                        format_func=lambda role: ROLE_NAMES.get(role, role),
                        key=f"role-choice-{uid}-{current}")
    st.caption(ROLE_DESCRIPTIONS[role])
    if st.button("Save role", type="primary", disabled=role == current):
        store.assign_role(user, uid, role)
        st.session_state.role_notice = f"{login} now has the {ROLE_NAMES.get(role, role)} site role."
        st.rerun()
    with st.expander("Delete accounts"):
        selected = st.multiselect("Accounts to delete", list(editable), format_func=lambda uid: editable[uid][0])
        if selected:
            usernames = sorted(editable[uid][0] for uid in selected)
            st.warning("This permanently removes the selected logins, profiles, photos and contact numbers. Tournament results are preserved.")
            st.text(", ".join(usernames))
            with st.form("delete-accounts-" + "-".join(sorted(selected))):
                confirmation = st.text_input("Type the usernames exactly as shown above")
                if st.form_submit_button("Permanently delete selected accounts"):
                    try:
                        store.delete_accounts(user, selected, confirmation)
                    except ValueError as error:
                        st.error(str(error))
                    else:
                        st.session_state.role_notice = f"Deleted {len(selected)} account(s)."
                        st.rerun()


def select_event(store, user, demo):
    rows = store.list_events()
    current = st.query_params.get("event")
    if current:
        if st.sidebar.button("All tournaments"):
            del st.query_params["event"]
            st.rerun()
        return current
    page_heading("Tournament desk", "CIE International Chess 2026")
    if user and user.get("siteRole") == "Superadmin":
        st.button("View registered members", on_click=open_member_directory)
    if "deleted_event" in st.session_state:
        st.success(f"Deleted tournament: {st.session_state.pop('deleted_event')}")
    can_create = user and (demo or user.get("siteRole") in ("Administrator","Superadmin"))
    if not user and not demo:
        actions = st.columns(2)
        if actions[0].button("Sign in", key="desk-login", type="primary", use_container_width=True):
            account_form(store, False)
        if actions[1].button("Create account", key="desk-signup", use_container_width=True):
            account_form(store, True)
    st.subheader("Tournaments")
    for eid, name, day in rows:
        if st.button(f"{name} · {day}", key="open-" + eid, use_container_width=True):
            st.query_params["event"] = eid
            st.rerun()
    if not rows:
        with st.container(border=True):
            st.markdown("**No tournaments yet**")
            st.caption("Create a tournament below to open registration." if can_create else
                       "Tournament registration will appear here when an administrator opens an event.")
    if can_create:
        with st.expander("New tournament", expanded=not rows):
            with st.form("create-event"):
                name = st.text_input("Tournament name")
                venue = st.text_input("Venue")
                day = st.date_input("Event date")
                time_control = st.text_input("Time control", "15 + 10")
                fmt = st.selectbox("Format", FORMATS)
                rounds = st.number_input("Swiss rounds (round robin uses field size)", 1, 30, 5)
                automatic = st.checkbox("Automatically publish rounds for round robin or Club Swiss", True)
                if st.form_submit_button("Create tournament", type="primary"):
                    eid = store.create(user, dict(name=name, venue=venue, date=str(day), time=time_control,
                                                  format=fmt, limit=rounds, autoPair=automatic))
                    st.query_params["event"] = eid
                    st.rerun()
    elif not user and rows:
        st.caption("Sign in or create an account to register as a player.")
    st.stop()


def event_screen(store, eid, user, demo):
    ev = store.event_view(eid, user)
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

    page_heading(ev["name"], f"{ev['venue']} · {ev['date']}")
    st.caption(f"{ev['format']} · {ev['time']} · {role} view")
    with st.container(key="event_summary"):
        summary = st.columns(3)
    summary[0].metric("Event status", ev["status"])
    summary[1].metric("Registered players", len(players))
    summary[2].metric("Current round", last["n"] if last else "—")
    if ev.get("pairingIssue") and arb:
        st.warning(ev["pairingIssue"])
    if not demo:
        st.caption("Tournament and registration link")
        st.code(st.context.url.split("?")[0].split("#")[0] + "?event=" + eid)
    if pre and mine is None and user:
        with st.expander("Register to play", expanded=not (arb or org)):
            with st.form(prefix + "-join"):
                player_name = st.text_input("Player name", value=user.get("fullName") or user["name"])
                contact = {} if demo else {"mobile": mobile_input(store.own_mobile(user))}
                ready = st.checkbox("I am at the venue and ready to play")
                if st.form_submit_button("Register"):
                    change("register", **{"self": True, "name": player_name, "checkIn": ready, **contact})
    elif pre and not user:
        if demo:
            st.info("Choose a player in the rehearsal sidebar to register.")
        else:
            st.info("Sign in to register for this tournament.")
            actions = st.columns(2)
            if actions[0].button("Sign in", key="event-login", type="primary", use_container_width=True):
                account_form(store, False)
            if actions[1].button("Create account", key="event-signup", use_container_width=True):
                account_form(store, True)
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
                         (role == "Judge" and state == "Published" and not g["result"]) or
                         (mine in (g["w"], g["b"]) and state == "Published" and not g["result"]))]
            if eligible:
                key = f"{prefix}-{n}"
                index = st.selectbox("Result entry board", eligible, key=key + "-board",
                                     format_func=lambda i: f"{i+1}. {names[round_['games'][i]['w']]} vs {names[round_['games'][i]['b']]}")
                game = round_["games"][index]
                if game.get("judgeReport"):
                    st.info(f"Judge {game['judgeReport']['name']} submitted {game['judgeReport']['result']}. Awaiting confirmation.")
                for pid, result in game["reports"].items():
                    st.write(f"{names[int(pid)]} reported {result}")
                with st.form(key + "-score-" + str(index)):
                    choices = ev["results"] if arb or role == "Judge" else [s for s in ev["results"] if "F" not in s]
                    score = st.selectbox("Result (White first)", choices, index=None)
                    reason = st.text_input("Reason for correction") if game["result"] else ""
                    if st.form_submit_button("Confirm result" if arb else "Report result"):
                        if not score:
                            raise ValueError("Choose a result.")
                        action = "judgeReport" if role == "Judge" else "report"
                        if arb:
                            action = "amend" if state == "Closed" else "result"
                        change(action,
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
        if ev.get("checkinContacts"):
            with st.expander(f"Check-in calls ({len(ev['checkinContacts'])})"):
                for pid, name, number in ev["checkinContacts"]:
                    contact = f'<a href="tel:{escape(number, quote=True)}">{escape(number)}</a>' if number else "No number on file"
                    st.html(f'<p>#{pid} · {escape(name)} &nbsp; {contact}</p>')
        if org and pre:
            with st.form(prefix + "-walkin"):
                name = st.text_input("Walk-in player name")
                walkin_mobile = mobile_input(label="Walk-in mobile number (optional)") if not demo else None
                if st.form_submit_button("Add player"):
                    change("register", name=name, mobile=walkin_mobile, **{"self": False})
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
        addresses = [person["email"] for person in ev["staff"]] + [item["actor"] for item in ev["audit"]]
        staff_ids = DEMO_STAFF_IDS if demo else store.staff_ids(addresses)
        if role == "Administrator":
            st.subheader("Event staff")
            for person in ev["staff"]:
                if person["email"] in staff_ids:
                    st.text(staff_ids[person["email"]] + " · " + person["role"])
            with st.form(prefix + "-staff"):
                staff_id = st.text_input("Staff assignment ID", placeholder="S0001")
                assignment = st.selectbox("Event role", ["Organizer", "Arbiter", "Remove"])
                if st.form_submit_button("Save staff assignment"):
                    if demo:
                        staff_id = next((address for address, code in DEMO_STAFF_IDS.items()
                                         if code == staff_id.strip().upper()), staff_id)
                    change("staff", email=staff_id, role=assignment)
        if arb and ev["audit"]:
            with st.expander("Recent changes"):
                st.table([{"When": a["at"], "Account": staff_ids.get(a["actor"], a["actor"]), "Change": a["detail"]}
                          for a in reversed(ev["audit"])])
        if role == "Administrator":
            with st.expander("Delete tournament"):
                st.warning("Deleting this tournament permanently removes its entries, pairings, scores and standings.")
                st.text(ev["name"])
                with st.form(prefix + "-delete"):
                    confirmation = st.text_input("Type the exact tournament name to confirm")
                    if st.form_submit_button("Permanently delete tournament"):
                        try:
                            store.delete_event(eid, ev["version"], user, confirmation)
                        except ValueError as error:
                            st.error(str(error))
                        else:
                            st.session_state.deleted_event = ev["name"]
                            st.query_params.pop("event", None)
                            st.rerun()


def main():
    st.html(Path(__file__).with_name("mobile.css"))
    store, demo = storage()
    if demo:
        st.info("Private rehearsal · Your changes last for this browser session. Configure DATABASE_URL for a shared tournament.")
    user = account(store, demo)
    if user and user.get("siteRole") == "Superadmin":
        page = st.sidebar.radio("Workspace", ["Tournament desk", "User management"], key="workspace")
        if page == "User management":
            if "role_notice" in st.session_state:
                st.success(st.session_state.pop("role_notice"))
            manage_users(store, user)
            return
    if demo and user:
        st.sidebar.caption("Rehearsal staff ID: " + DEMO_STAFF_IDS[user["email"]])
    event_screen(store, select_event(store, user, demo), user, demo)


try:
    main()
except ValueError as error:
    st.error(str(error))
