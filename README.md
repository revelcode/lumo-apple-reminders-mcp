# Apple Reminders for Lumo

Use [Lumo Desktop](https://proton.me/support/lumo-connectors) to search Apple Reminders, create recurring tasks, update lists of reminders, and mark tasks complete. This independent MCP connector runs on **macOS** and uses Apple's EventKit. It can work with iCloud and other accounts configured in Reminders on the same Mac.

> **Try a read first.** Ask Lumo “Which reminders are open in my Groceries list?” Substitute a list you actually use. Before making changes, set the write tools to **Ask human** in Lumo.

## Quick start

You'll need a Mac with Reminders configured, [Python 3.12](https://www.python.org/downloads/macos/), and Lumo Desktop or another MCP client that supports local stdio servers. Use a private local folder outside cloud sync. The service creates a temporary access token there.

### 1. Install

In Terminal, clone the repository and run the installer. Alternatively, download the ZIP from GitHub, extract it and run the last command inside the extracted folder.

```bash
git clone https://github.com/revelcode/lumo-reminders-mcp.git
cd lumo-reminders-mcp
bash install.sh
```

The installer creates a Python environment in `.venv`, installs the dependencies and prints two paths labeled **Command** and **Argument**. Keep them handy. If Python is installed in a custom location, run `PYTHON_BIN="/path/to/python3.12" bash install.sh`.

### 2. Start the service

```bash
bash start.command
```

Leave this Terminal window open. Press **Control-C** there to stop the service. For optional startup at login, stop the manual service first and run `bash install.sh --login`. This creates a LaunchAgent that opens one Terminal window when you sign in.

### 3. Connect Lumo

1. Open **Customize → Connectors → Add MCP server** in Lumo Desktop.
2. Select **Local (stdio)** and name the connector **Apple Reminders**.
3. Paste the full **Command** path from the installer into the command field. Add the **Argument** path as one argument, keeping any spaces in the path.
4. Open the connector's **Functions** tab. Set tools that change reminders to **Ask human**. Set deletion tools to **Deny** if you don't need them.
5. Ask Lumo to show your reminder lists. The first request for data may trigger a macOS permission prompt. If needed, check **System Settings → Privacy & Security → Reminders** for Terminal.

For details on action permissions, see [Proton's connector guide](https://proton.me/support/lumo-connectors). Moving the project changes the two paths. Run the installer in its final location.

## What you can ask

| Example | MCP tools |
| --- | --- |
| “Show my lists and tell me which ones I can edit.” | `list_lists` |
| “Find open tasks mentioning a dentist in the Family list.” | `list_items`, `search_items` |
| “Add a weekly reminder to water the plants, starting Saturday.” | `add_item`, `add_items` |
| “Move the due date of my library reminder to Friday.” | `update_item` |
| “Mark the groceries I picked up as complete.” | `complete_item`, `complete_items` |
| “Preview the completed tasks in Groceries before clearing them.” | `delete_item`, `delete_items`, `clear_completed` |

**Choosing the right list.** Unfiltered reads can span all accounts. New reminders use the Mac's default list unless you specify one. Choose a `list_id` when two lists have the same name. Use `item_id` for reminders with duplicate titles. A batch fails if a target is ambiguous, duplicated or read-only.

**Dates.** Use `2027-01-10` for an all-day task or `2027-01-10T09:00` for a time. Append `Z` or an offset such as `-05:00` to specify a time zone offset. A due date alone does not explicitly create an alarm. Recurrence supports daily, weekly, monthly and yearly intervals.

**Deleting reminders.** The first call returns a preview. Review the selection before approving the second call. The client must supply the single-use confirmation within five minutes. The service rejects changed selections. The token checks which items were previewed. Human approval depends on your client's permissions. Without a list filter, `clear_completed` covers **all lists**.

## Privacy and security

Lumo launches `bridge_stdio.py`, which connects to the Terminal service at `127.0.0.1:8765` on your Mac. The service generates a new credential each time it starts. No Apple ID password or iCloud API key is needed. The connector does not expose a public server.

- Your MCP client receives the results of its requests, which can include account names, titles and notes. Review its privacy and approval settings.
- Other programs running under your Mac account may be able to read the token. Keep `.reminders-token` private. Avoid port forwarding, shared folders and uploads of installed project directories.
- If a write is interrupted, check Reminders before retrying. Changes can sync to other devices and shared lists.

## Checks and troubleshooting

Run these from the project folder in a second Terminal window.

| Command | Purpose |
| --- | --- |
| `bash install.sh --check` | Verify the installation and tool catalog. |
| `.venv/bin/python bridge_stdio.py --check` | Check the running service and authentication without opening Reminders. |
| `.venv/bin/python bridge_stdio.py --check-access` | Request access to list metadata. This may prompt for permission. |
| `.venv/bin/python -B -m unittest -v test_reminders` | Exercise all 11 tools using a simulated store and a temporary loopback port. |

The automated tests use synthetic reminders. They do not exercise native permission prompts or iCloud synchronization. The invalid-host warning during the HTTP test is expected.

If the port is in use, check whether the service is already running before starting another copy. If Lumo cannot connect, run the service check and verify the two absolute paths.

## Uninstall

Remove the connector from Lumo and stop the service with Control-C. If you enabled login startup, remove just this project's login item from Terminal.

```bash
agent="$HOME/Library/LaunchAgents/io.github.revelcode.lumo-reminders-mcp.plist"
launchctl bootout "gui/$(id -u)" "$agent"
rm -i "$agent"
```

You can then move the project folder to the Trash. Removing the connector leaves your reminders in place.

## License

[MIT](LICENSE). This community project is independent of Apple and Proton.
