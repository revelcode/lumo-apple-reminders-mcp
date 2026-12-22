# Lumo Apple Reminders MCP

Use [Lumo Desktop](https://proton.me/support/lumo-connectors) to plan your day, search Apple Reminders, manage lists, schedule recurring tasks, set alerts and review completed work. This independent MCP connector runs on **macOS** and uses Apple's EventKit. It can work with iCloud and other accounts configured in Reminders on the same Mac.

> **Try a read first.** Ask Lumo “Which reminders are open in my Groceries list?” Substitute a list you actually use. Before making changes, set the write tools to **Ask human** in Lumo.

[Usage and license](#usage-and-license)

## Quick start

You'll need a Mac with Reminders configured, [Python 3.12](https://www.python.org/downloads/macos/), and Lumo Desktop or another MCP client that supports local stdio servers. Install the Xcode Command Line Tools for the local build. Use a private local folder outside cloud sync.

**No open Terminal window is needed during use.** Lumo starts **Reminders Helper** when the connector connects and the helper exits on disconnect. No login item or TCP service is required.

### 1. Install

In Terminal, clone the repository and run the installer. Alternatively, download the ZIP from GitHub, extract it and run the last command inside the extracted folder.

```bash
git clone https://github.com/revelcode/lumo-apple-reminders-mcp.git
cd lumo-apple-reminders-mcp
bash install.sh
```

The installer creates a Python environment, installs the dependencies, builds and locally signs **Reminders Helper.app**, and prints two paths labeled **Command** and **Argument**. Keep them handy. If Python is installed in a custom location, run `PYTHON_BIN="/path/to/python3.12" bash install.sh`.

Close Terminal when setup finishes. Lumo opens the helper in the background. You do not need to open it yourself.

### 2. Connect Lumo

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
3. Ask Lumo “Show me my Apple Reminders lists.” Allow **Reminders Helper** to access Reminders when macOS asks. Approving Terminal in a previous version does not grant permission to the new helper. Check **System Settings → Privacy & Security → Reminders** if needed. You can revoke access there at any time.

See [Proton’s connector guide](https://proton.me/support/lumo-connectors) for action permissions. If you move the project, rerun the installer in its new location and update both paths in Lumo.

## Smaller tool replies

Use `find_items` with a list, search term, or date window to narrow a search. Use `daily_briefing` for totals by due date. Its limit applies to examples in each group. For every matching reminder, follow `next_offset` until it is empty. Ask for `list_items` when you need the entire list.

The connector removes formatting whitespace from generated JSON while preserving field values, IDs, and row order. If the launcher is Lumo Desktop or Lumo Tools on macOS, the connector also sends each matching result once in `structuredContent`. Unknown launchers keep both text and structured output. No setting is required.

If a client shows blank results, set `LUMO_MCP_OUTPUT=portable` in its **Environment** field and reconnect. This keeps the text copy. Use `LUMO_MCP_OUTPUT=structured` only for a client that reads structured results. Neither mode changes permissions, available tools, previews, or the amount of data a query selects.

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
- **Flags and parent lookup** use macOS Automation. macOS may separately ask for permission to let Reminders Helper control Reminders. These actions depend on compatible reminder IDs. Parent lookup is read-only. The connector cannot reparent native subtasks.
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

1. Finish pending actions and disconnect Apple Reminders in Lumo. If you used the old service, press **Control-C** in its Terminal window once.
2. In an unmodified checkout, run the following commands from the existing project directory.

```bash
git pull --ff-only
bash install.sh
```

3. Close Terminal and reconnect Apple Reminders in Lumo. If the installation folder is unchanged, keep the existing **Command** and **Args**. Check the Functions tab for all 40 tools. Ask to see your reminder lists to confirm access.

The installer removes the old Terminal login item only when it matches this installation. It preserves custom login items. If you installed from a ZIP, follow the first-time instructions and update both paths if the folder changed. A moved installation may still have an old login item pointing to its former folder. Review that item before removing it.

## Privacy and security

Lumo starts `bridge_stdio.py`. The bridge verifies the local app signature and uses a private, single-use Unix socket to communicate with the helper. It removes the socket name before sending MCP requests. There is no web server, saved connection token or Apple ID password. The helper runs in your signed-in macOS session.

- The helper requests macOS Reminders access when you first ask it to work with reminders. Connecting and listing tools alone do not request access. Rebuilding the app may require permission again.
- Limit access to the project and your Mac account. Other software running as your user can potentially invoke the connector. Only connect clients you trust. Your client receives the results of its requests, including any names, titles and notes in them.
- Preview confirmations belong to the current connection. After reconnecting, request a fresh preview. Check Reminders before repeating an interrupted change. Edits may sync to other devices and shared lists.

## Checks and troubleshooting

These optional commands run in the installation directory. Normal use does not require Terminal.

| Command | Purpose |
| --- | --- |
| `bash install.sh --check` | Verify the local build, dependencies, signature and tool catalog. |
| `.venv/bin/python bridge_stdio.py --check` | Start a temporary helper and verify discovery of all 40 tools without reading reminders. |
| `.venv/bin/python bridge_stdio.py --check-access` | Also test list access. This can prompt for permission and does not print list names. |
| `.venv/bin/python -B -m unittest -v test_reminders test_compact_results` | Exercise all 40 tools with a disposable app and synthetic reminders. |

If the helper cannot start, run the checks in a signed-in Mac desktop session. Confirm both absolute paths, then rerun `bash install.sh` if the helper is missing or out of date. If permission is denied, enable **Reminders Helper** in **System Settings → Privacy & Security → Reminders** and reconnect. Flags and parent lookup may also require **Automation → Reminders Helper → Reminders**.

The automated tests simulate Automation and Shortcut responses. They do not test real permission prompts, iCloud synchronization, notification delivery or your Shortcut.

## Uninstall

Disconnect and remove Apple Reminders from Lumo. Remove access for **Reminders Helper** in **System Settings → Privacy & Security → Reminders** and, if present, **Automation**. Move the installed project folder to the Trash. This leaves your reminders and any user-created Shortcuts in place.

## Usage and license

You may install and use this connector for yourself or within your organization. You keep the rights to your own reminders and lists. To share the connector, send a link to this repository.

The [Revel Code Use-Only License](LICENSE) requires prior written permission from Revel Code to modify or redistribute the connector, host it for others, or provide installation or integration services to third parties.

### Earlier versions

The version at [commit 89febec](https://github.com/revelcode/lumo-apple-reminders-mcp/tree/89febeccab44a238d59d62ac8b9796f88258505c) and earlier versions were released under the [MIT license](https://github.com/revelcode/lumo-apple-reminders-mcp/blob/89febeccab44a238d59d62ac8b9796f88258505c/LICENSE). Those permissions still apply to that material.

This project is independent of Apple and Proton.
