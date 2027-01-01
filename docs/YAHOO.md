# Connect Yahoo

With Yahoo connected, one click reads every team in your league, this week's opponent, the schedule and standings, the league's rules and the injuries Yahoo reports. Typing players by hand disappears. Private leagues work, because you sign in with your own account on Yahoo's page. The app never sees your password and only reads.

## Yahoo has to approve the app first

Since July 2026 Yahoo reviews every app that wants fantasy data. Until it approves, signing in works but every fantasy request is refused, and the site says so.

1. Apply at https://sports.yahoo.com/developer/access/. Say what the app does, which data it reads and who uses it.
2. After the approval, follow Yahoo's steps to sign its agreement and to create an app with read access to Fantasy Sports.
3. Put the app's client ID and secret in `.env` and restart the API:

   ```dotenv
   YAHOO_CLIENT_ID=...
   YAHOO_CLIENT_SECRET=...
   YAHOO_REDIRECT_URI=oob
   ```

   `oob` makes Yahoo show a code to paste. If your app needs a redirect address, use the same one here, for example `https://localhost:8000`. The browser then lands on a page that does not load; paste its whole address instead of the code.
4. On the board, press **Players**, then **Connect Yahoo**.

## What is kept

The token is stored in `data/yahoo_token.json`, readable only by you and ignored by Git. **Disconnect Yahoo** deletes it. You can also remove the app in your Yahoo account settings.

## Not checked yet

The connection was built from Yahoo's published format and tested against a made-up Yahoo in `backend/tests/fake_yahoo.py`. It has not read a real league yet. Players on waivers are treated as free agents.
