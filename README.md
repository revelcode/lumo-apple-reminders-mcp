# Lumo Apple Reminders MCP

Use [Lumo Desktop](https://proton.me/support/lumo-connectors) to plan your day, search Apple Reminders, manage lists, schedule recurring tasks, set alerts and review completed work. This independent MCP connector runs on **macOS** and uses Apple's EventKit. It can work with iCloud and other accounts configured in Reminders on the same Mac.

> **Try a read first.** Ask Lumo “Which reminders are open in my Groceries list?” Substitute a list you actually use. Before making changes, set the write tools to **Ask human** in Lumo.

[Usage and license](#usage-and-license)

## Quick start

You'll need a Mac with Reminders configured, [Python 3.12](https://www.python.org/downloads/macos/), and Lumo Desktop or another MCP client that supports local stdio servers. Use a private local folder outside cloud sync. The service creates a temporary access token there.

### 1. Install

In Terminal, clone the repository and run the installer. Alternatively, download the ZIP from GitHub, extract it and run the last command inside the extracted folder.

```bash
git clone https://github.com/revelcode/lumo-apple-reminders-mcp.git
cd lumo-apple-reminders-mcp
bash install.sh
```

The installer creates a Python environment in `.venv`, installs the dependencies and prints two paths labeled **Command** and **Argument**. Keep them handy. If Python is installed in a custom location, run `PYTHON_BIN="/path/to/python3.12" bash install.sh`.

### 2. Start the service

```bash
bash start.command
```

Leave this Terminal window open. Press **Control-C** there to stop the service. For optional startup at login, stop the manual service first and run `bash install.sh --login`. This creates a LaunchAgent that opens one Terminal window when you sign in.

### 3. Connect Lumo

Open **Customize → Connectors → Add MCP server** in Lumo Desktop. Use the paths printed by `bash install.sh` on **your Mac**.

| Lumo field | What to enter |
| --- | --- |
| **ID** | `apple-reminders` |
| **Display name** | `Apple Reminders` |
| **Description (optional)** | Manage Apple and iCloud reminders, lists, dates, alerts, recurring tasks, note tags and checklists. Summarize upcoming and completed work. |
| **Transport** | `Local (command)` (stdio) |
| **Command** | Paste the installer’s **Command** path ending in `/.venv/bin/python`. |
| **Args (one per line)** | Paste the installer’s **Argument** path ending in `/bridge_stdio.py` as a single line. |
| **Environment** | Leave blank. |
| **Secret environment** | Leave blank. |

Copy each complete path, including any spaces, without quotes or the field label. If you need the paths again, run these commands in the installed project folder. The first line is **Command** and the second is **Args**.

```bash
printf '%s\n' "$(pwd -P)/.venv/bin/python" "$(pwd -P)/bridge_stdio.py"
```

1. Click **Add server**, then **Connect**. Lumo should discover 40 tools.
2. In the connector’s **Functions** tab, set tools that change reminders to **Ask human**. Choose **Deny** for deletion tools if you don’t need them.
3. Ask Lumo “Show me my Apple Reminders lists.” Allow Reminders access when macOS prompts you. If needed, check **System Settings → Privacy & Security → Reminders** for Terminal.

See [Proton’s connector guide](https://proton.me/support/lumo-connectors) for action permissions. If you move the project, rerun the installer in its new location and update both paths in Lumo.

## What you can ask

The connector exposes 40 tools, including the original 11. Ask in ordinary language. For a first test, try “Give me my daily briefing. Don't change anything.”

| Try asking Lumo | Tools |
| --- | --- |
| “Which lists can I edit? Show open reminders in Travel.” | `list_lists`, `list_items` |
| “Find the dentist appointment and show its details.” | `search_items`, `get_item` |
| “Which high-priority items are due this week and have no alert?” | `find_items` |
| “What's overdue? Give me a day-by-day agenda for the next 14 days.” | `daily_briefing`, `agenda` |
| “Show last week's completed tasks and a count by day and list.” | `completion_history`, `productivity_report` |
| “Find possible duplicates in Travel. Leave them alone.” | `find_duplicates` |
| “Make a trip list and rename it to Summer Trip.” | `create_list`, `rename_list` |
| “Add a packing reminder with a link, a start time and a checklist.” | `add_item`, `add_items` |
| “Change the due time to Friday at 2 PM and append the confirmation number.” | `update_item`, `append_note` |
| “Preview moving these reminders to Summer Trip.” | `move_items` |
| “Copy my packing checklist for a new trip with the steps unchecked.” | `copy_as_template` |
| “Preview making these errands high priority and moving them two days later.” | `set_priorities`, `reschedule_items` |
| “Repeat the review on the last Friday of each month for six occurrences.” | `set_recurrence` |
| “Add an alert 30 minutes before it's due. Show me which alert would be removed.” | `set_alarm`, `remove_alarm` |
| “Alert me when I leave this location. I'll provide the coordinates.” | `set_location_alarm` |
| “Show my note tags and add #travel to the packing tasks.” | `list_tags`, `edit_tags`, `batch_edit_tags` |
| “Group these tasks under a Before Departure section in their notes.” | `list_sections`, `set_section` |
| “Check off Tickets on the packing checklist.” | `edit_checklist` |
| “Which reminders are flagged? Flag the passport renewal.” | `list_flagged`, `set_flag` |
| “Does this subtask have a parent reminder?” | `parent_reminder` |
| “Read this reminder's native Apple tags using my configured Shortcut.” | `native_tags` |
| “Mark these tasks done.” “Preview reopening the ones I completed by mistake.” | `complete_item`, `complete_items`, `reopen_items` |
| “Preview the completed tasks in Groceries before clearing them.” | `delete_item`, `delete_items`, `clear_completed` |

### Which features appear in Apple Reminders?

- **Lists and reminders** use EventKit. New reminders use the Mac's default list unless you specify one. Reads without a list filter can span accounts. Use `list_id` and `item_id` to distinguish duplicate names. Moves stay in one account. Copies from templates omit dates, alerts, repeat rules, attachments, flags and native tags. Review the destination, especially if a list is shared.
- **Sections, checklists and portable tags** live in a readable `[Lumo Reminders]` block at the end of Notes. They sync as text. They do not create Apple board columns, native subtasks or entries in the Apple tag browser. A checklist step has no separate due date. Lumo can also find existing #hashtags in titles and notes. Tag removal only edits the managed block. Unrecognized blocks are left as plain text.
- **Flags and parent lookup** use macOS Automation. Terminal may ask for permission to control Reminders. These actions depend on compatible reminder IDs. Parent lookup is read-only. The connector cannot reparent native subtasks.
- **Native Apple tags** require a trusted, user-created [Apple Shortcut](NATIVE-TAGS.md). This optional adapter is disabled until configured. You can deny `native_tags` in Lumo and still use all note features.

### Dates, repeat rules and alerts

Use `2027-01-10` for an all-day task or `2027-01-10T09:00` for a time. Append `Z` or an offset such as `-05:00` to specify an instant. Choose a due date as the first occurrence before setting a repeat rule. Daily, weekly, monthly and yearly schedules support intervals, selected weekdays where applicable, occurrence limits and end dates. Availability depends on the account.

- Search by due, start, creation, modification or completion date. Inclusive calendar bounds and relative windows use the Mac's time zone. Weeks begin Monday. Today's all-day tasks become overdue tomorrow. A timed task becomes overdue when its time passes.
- A briefing lists late tasks under **Overdue**. The **Today** date filter includes earlier times too. The agenda shows stored reminders, without projecting future repeats. Reports count the completion records still available in Reminders.
- A due date alone does not explicitly add an alert. Choose an absolute time, minutes from now, or minutes before a timed due date for a single alert. A relative alert uses a timed **start**. Notification delivery depends on macOS, the account and user settings.
- Editing a date with `update_item` leaves absolute alerts unchanged. `reschedule_items` previews calendar-day shifts to due dates, existing starts and absolute alerts by default. It leaves recurrence rules unchanged.
- Location alerts require a compatible account, Location Services and supplied coordinates. The connector does not look up your current location. Only share coordinates you want your MCP client to process.

### Review changes

Deletes, moves, template copies, bulk rescheduling, bulk priority and tag edits, bulk reopening and alarm removal return a preview before applying changes. Review the selection and the destination before approving. Each confirmation is single-use and expires after five minutes. Changed selections require a new preview. Without a list filter, `clear_completed` covers **all lists**.

Other edits can take effect immediately. **Use Ask human on write tools** for approval in Lumo. Preview tokens alone cannot verify that a human approved an action. If you prefer read-only access, deny every action that can change data, including the optional native tag adapter.

## Updating an existing installation

Stop the service with **Control-C** in its Terminal window. For an unmodified Git checkout, run these commands in the existing project folder.

```bash
git pull --ff-only
bash install.sh
bash start.command
```

If Git reports conflicting edits, save your changes before continuing. For a ZIP install, extract a fresh copy in a private folder, follow the install steps and update your Lumo paths. Keep an existing login item pointed at the same folder or remove the old login item before enabling a new one.

Reconnect the existing Lumo connector to refresh its Functions tab. Review the permissions for newly discovered tools. When the installation path stays the same, the Command and Args stay the same too.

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
| `.venv/bin/python -B -m unittest -v test_reminders` | Exercise all 40 tools using a simulated store and a temporary loopback port. |

The automated tests use synthetic reminders and simulated Automation and Shortcut responses. They do not test real permission prompts, iCloud synchronization, notification delivery or your Shortcut. The invalid-host warning during the HTTP test is expected.

If the port is in use, check whether the service is already running before starting another copy. If Lumo cannot connect, run the service check and verify the two absolute paths.

## Uninstall

Remove the connector from Lumo and stop the service with Control-C. If you enabled login startup, remove just this project's login item from Terminal.

```bash
agent="$HOME/Library/LaunchAgents/io.github.revelcode.lumo-reminders-mcp.plist"
launchctl bootout "gui/$(id -u)" "$agent"
rm -i "$agent"
```

You can then move the project folder to the Trash. Removing the connector leaves your reminders in place.

## Usage and license

You may install and use this connector for yourself or within your organization. You keep the rights to your own reminders and lists. To share the connector, send a link to this repository.

The [Revel Code Use-Only License](LICENSE) requires prior written permission from Revel Code to modify or redistribute the connector, host it for others, or provide installation or integration services to third parties.

### Earlier versions

The version at [commit 89febec](https://github.com/revelcode/lumo-apple-reminders-mcp/tree/89febeccab44a238d59d62ac8b9796f88258505c) and earlier versions were released under the [MIT license](https://github.com/revelcode/lumo-apple-reminders-mcp/blob/89febeccab44a238d59d62ac8b9796f88258505c/LICENSE). Those permissions still apply to that material.

This project is independent of Apple and Proton.
