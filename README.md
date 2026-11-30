# Boardroom Chess

Boardroom manages individual over-the-board tournaments. The included server shares registrations, rounds and standings between accounts. Event data persists in SQLite.

## Try the site immediately

### Host on Streamlit Community Cloud

Open [Streamlit Community Cloud](https://share.streamlit.io/), sign in with the GitHub account that has access to this repository, and choose **Create app**. Select repository `rm4703/ChessManager`, branch `main`, and main file `streamlit_app.py`. Under **Advanced settings**, select Python 3.12, then deploy. The Python requirements include the Node runtime used by the tournament engine.

With empty secrets, each browser session gets its own temporary rehearsal. For a shared event, create a persistent PostgreSQL database and paste its connection string into the app's **Secrets** settings using the following format. Use the database provider's real credentials and an account that can create tables. Keep that string out of GitHub.

```toml
DATABASE_URL = "postgresql://USERNAME:PASSWORD@HOST:5432/DATABASE?sslmode=require"
```

For a fresh deployment, set `DATABASE_URL` in your local shell and run `python scripts/provision_superadmin.py` once. The command prompts for the initial password. The CIE deployment already has its own provisioned superadmin.

Players and staff use **Create account** to register. The superadmin signs in and opens **User management** to assign site-wide roles. Registration desk staff manage entries and attendance. Judges submit board results, and chief arbiters or administrators confirm them. Site administrators and the superadmin can create tournaments and share their registration links. An existing event owner retains administrator access to that event. Event-specific staff assignments override the site-wide registration desk, judge or chief arbiter role for that tournament.

For a local rehearsal, run `python -m pip install -r requirements.txt`, then `python -m streamlit run streamlit_app.py`.

### Open the single-file preview

Open **Boardroom-Preview.html** in a browser to rehearse a tournament on one device without installing anything. Use the account selector to rehearse as the organizer or either of two players. Its data stays in that browser. Use the server below for shared events and separate accounts.

## Open on Windows

Install Node.js 24 or newer, extract the full ZIP, and double-click **Start-Boardroom.cmd**. Open http://127.0.0.1:5184. The self-hosted edition includes prebuilt web assets and starts without a package download. On another operating system run `node selfhost/server.mjs` from the extracted folder.

The first screen contains clearly marked sample events. Choose **New tournament**, create an account, then choose **New tournament** again. A new event starts with an empty roster. Each event creator administers that event.

## Run a competition

1. Choose the venue, date, time control, format and Swiss round count. In round robin the checked-in field determines the number of rounds.
2. Use **Copy registration link** on the tournament page. Each player opens the link, signs in or creates an account, and registers their name. They can check in during registration if already at the venue, or return later and select **Check in**. Organizers can add walk-in players.
3. For staff access, the organizer or arbiter opens their avatar and gives the administrator their generated staff assignment ID. The administrator uses **Event details → Manage staff**. Hosted Sites sign-in instead uses the staff member's sign-in email.
4. For a new round-robin or Club Swiss event, the arbiter selects **Start tournament** once after check-in. Boardroom generates and publishes boards and colours. Players open the event link to find their board.
5. Players report results, and the arbiter confirms each board. Confirming the last outstanding board closes the round and publishes the next pairings automatically. The final round publishes final standings. If pairing pauses, the app keeps the confirmed scores and displays the reason. Switch to arbiter review under **Event details** before the last confirmation if a withdrawal or break is planned. Older events keep arbiter review until enabled. Swiss import retains its external pairing workflow.

## Formats and scoring

- Single round robin plays each pair once. An odd field has a zero-point rest. After the field is fixed, enter absences as forfeits.
- Club Swiss is an unrated score-based system for up to 128 active players. It avoids rematches, considers colour history and assigns an eligible bye for an odd field. It can stop if it cannot find an eligible arrangement.
- Swiss import accepts arbiter-generated White and Black IDs, one comma-separated pair per line. Use 0 for a pairing-allocated bye. IDs refer to the Boardroom roster. Use the pairing and reporting procedures appropriate to your rated event. The app does not claim FIDE certification or import proprietary Swiss-Manager files.
- Scoring uses 1, ½ and 0. Standings rank by points, then wins in played games. Remaining ties share a rank. Check your event regulations before opening registration.

## Give others online access

The included server listens on loopback by default. For internet access, run it on a host with persistent disk behind an HTTPS reverse proxy. Set `BOARDROOM_ORIGIN` to the public HTTPS origin used by all visitors. Set `PORT` and `BOARDROOM_HOST` if the proxy needs a different listener. Keep one running instance on the same SQLite volume. The self-hosted build provides player accounts, password hashing, sessions and event-specific staff assignments. Data is stored under `selfhost/data` or the directory in `BOARDROOM_DATA`. Stop the server before copying that directory for a backup. Keep the data folder outside publicly served assets.

## Source and verification

The app and tournament logic are in `app/` and `lib/`. The Sites edition uses a D1 database and platform sign-in. Its schema migration is in `drizzle/`. Run `node scripts/check-chess.mjs` to replay competition scenarios. To rebuild the frontend from source install the locked dependencies with `npm ci`, then run `node selfhost/build.mjs` for the self-hosted edition or `npm run build` for Sites. The self-hosted edition ships with its frontend already built.
