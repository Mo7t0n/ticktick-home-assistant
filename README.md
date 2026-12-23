# Home Assistant TickTick Integration

[![GitHub Release](https://img.shields.io/github/v/release/Mo7t0n/ticktick-home-assistant?style=for-the-badge&color=%231CB00A)](https://github.com/Mo7t0n/ticktick-home-assistant/releases)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5?style=for-the-badge)](https://hacs.xyz/docs/faq/custom_repositories/)
[![HACS validation](https://img.shields.io/github/actions/workflow/status/Mo7t0n/ticktick-home-assistant/validate.yaml?branch=main&label=HACS&style=for-the-badge)](https://github.com/Mo7t0n/ticktick-home-assistant/actions/workflows/validate.yaml)
[![hassfest](https://img.shields.io/github/actions/workflow/status/Mo7t0n/ticktick-home-assistant/hassfest.yml?branch=main&label=hassfest&style=for-the-badge)](https://github.com/Mo7t0n/ticktick-home-assistant/actions/workflows/hassfest.yml)
[![License](https://img.shields.io/github/license/Mo7t0n/ticktick-home-assistant?style=for-the-badge)](LICENSE)

Integration implements [TickTick Open API](https://developer.ticktick.com/docs#/openapi) with support for [To-do list](https://www.home-assistant.io/integrations/todo/) entities and exposes it as services in Home Assistant, allowing you to manage your tasks and projects programmatically.

This is a fork of [Hantick/ticktick-home-assistant](https://github.com/Hantick/ticktick-home-assistant) by [Hantick](https://github.com/Hantick), maintained by [Mo7t0n](https://github.com/Mo7t0n) with note lists as sensors and a custom `ticktick-list-card` Lovelace card.

## Requirements

- Home Assistant 2026.10 or newer.
- A TickTick account and a TickTick developer app (free) for the OAuth sign-in.

## Installation

1. Navigate to [TickTick Developer](https://developer.ticktick.com/manage) and click `New App`
2. Name your app and set `OAuth redirect URL` to `https://my.home-assistant.io/redirect/oauth` or your instance url i.e `http://homeassistant.local:8123`
3. In HACS, open the menu → **Custom repositories**, add `https://github.com/Mo7t0n/ticktick-home-assistant` with type **Integration**, then download **TickTick** and restart Home Assistant. Or let this button do the adding for you:

   [![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Mo7t0n&repository=ticktick-home-assistant&category=integration)
4. In Settings → Devices & services, use the dotted menu to create new application credentials (`/config/application_credentials`). Enter the OAuth client ID and secret from the TickTick app here.
5. Add the **TickTick** integration under Settings → Devices & services → **Add integration** and sign in to TickTick.
6. Every TickTick list now turns up as a device named after the list, with a `sensor` entity (task lists and note lists alike) and, for task lists, a `todo` entity.

## Configuration

After setup, Settings → Devices & services → TickTick → **Configure** offers:

| Option | Default | Description |
| --- | --- | --- |
| Sync interval (minutes) | 1 | How often the lists are fetched from TickTick (1–1440). |

To sign in with another TickTick account or other application credentials, use **Reconfigure** in the integration's menu.

## Features

- **Lists as sensors** — every TickTick list (task or note) gets a `sensor` entity with the item count as state and the full list content (title, due date, priority, tags, checklist items, ...) as the `items` attribute, usable in templates/automations.
- **Dashboard card** — bundled `ticktick-list-card` Lovelace card that renders a list like the TickTick app.

  ![Dashboard card](custom_components/ticktick/www/dashboard-card.png)

  ```yaml
  type: custom:ticktick-list-card
  entity: sensor.__name__
  ```

  - Sorting (due date, priority, start date, title, or tag) and filtering (priority, tag, due date), remembered per list and per Home Assistant user (each user gets their own choices on every device they log in on).
  - Grouping by due-date bucket or by tag, with drag-and-drop reordering of tag group headings.
  - Checklist support, including completing individual sub-items.
  - A detail popup per item showing its content, checklist, tags (addable/removable right there), and other properties.
  - A touch-optimization option for kiosk/tablet dashboards: larger checkbox tap targets, non-clickable row-preview links, and links in the detail popup opening in a near-fullscreen preview — live, or an automatically extracted reader view for pages that block embedding (recipe ingredients/instructions where available, the description for YouTube videos).
  - Matches automatically your Home Assistant theme.

- **Configurable sync interval** — polls TickTick once a minute by default; adjustable under Settings → Devices & services → TickTick → **Configure**.

## How data is updated

The integration polls TickTick's open API: every sync interval it fetches all open lists and their open tasks. Lists created, renamed, archived or deleted in TickTick are picked up on the next sync, no restart needed; deleted lists lose their device and entities. Changes made from Home Assistant (to-do actions, the dashboard card) are sent to TickTick right away.

## Actions

All actions take TickTick IDs. A list's ID is in the `project_id` attribute of its sensor, task and checklist item IDs are in the sensor's `items` attribute (or in the response of `ticktick.get_projects` / `ticktick.get_task`). Every action also accepts an optional `config_entry_id`, needed only when more than one TickTick account is set up.

| Action | Fields | Returns |
| --- | --- | --- |
| `ticktick.get_projects` | – | All lists |
| `ticktick.get_task` | `projectId`, `taskId` | The task |
| `ticktick.create_task` | `projectId`, `title`, optional `content`, `desc`, `isAllDay`, `startDate`, `dueDate`, `timeZone`, `repeatFlag`, `reminders`, `priority`, `sortOrder`, `tags` | The new task |
| `ticktick.update_task` | `projectId`, `taskId` and any of the fields above; only the fields given change, an empty `tags` list removes all tags | The task (optional) |
| `ticktick.complete_task` | `projectId`, `taskId` | – |
| `ticktick.complete_subtask` | `projectId`, `taskId`, `itemId` | – |
| `ticktick.delete_task` | `projectId`, `taskId` | – |

Dates use the format `yyyy-MM-dd HH:mm:ss` and the Home Assistant time zone unless `timeZone` is given. `priority` is one of `none`, `low`, `medium`, `high` (upper case works too).

The standard to-do actions (`todo.add_item`, `todo.update_item`, `todo.remove_item`, `todo.get_items`) work on the to-do entities too.

## Examples

Put the laundry on the list every Sunday morning:

```yaml
automation:
  - alias: Laundry reminder
    triggers:
      - trigger: time
        at: "08:00:00"
    conditions:
      - condition: time
        weekday: sun
    actions:
      - action: todo.add_item
        target:
          entity_id: todo.household
        data:
          item: Laundry
          due_date: "{{ now().date() }}"
```

Create a task with a due time, priority and tag, and use the new task's ID afterwards:

```yaml
actions:
  - action: ticktick.create_task
    data:
      projectId: "{{ state_attr('sensor.household', 'project_id') }}"
      title: Take out the bins
      dueDate: "2026-12-28 19:00:00"
      priority: high
      tags: [home]
    response_variable: created
  - action: persistent_notification.create
    data:
      message: "Created task {{ created.data.id }}"
```

Show how many tasks are open in a template: `{{ states('sensor.household') }}`.

## Known limitations

- TickTick's open API only returns open tasks. Completed tasks don't show up, and a completed task can't be reopened from Home Assistant.
- Lists shared with you that you may only read can't be changed from Home Assistant; TickTick refuses the request.
- Tasks aren't pushed by TickTick, changes made in the TickTick app arrive with the next sync (one minute by default).

## Troubleshooting

- **"Reauthentication required"**: TickTick no longer accepts the saved sign-in (for example after the token expired or the developer app was changed). Click **Reconfigure/Re-authenticate** in the notification or on the integration and sign in again; entities and history stay.
- **Entities unavailable**: TickTick couldn't be reached during the last sync. The integration retries on the next sync and logs once when it is back.
- **Card shows "Custom element doesn't exist"**: reload the page once after updating; the card is registered as a dashboard resource automatically. If your dashboards' resources are managed in YAML, add `/ticktick_files/ticktick-list-card.js` as a `module` resource yourself.
- For a bug report, add the diagnostics (integration menu → **Download diagnostics**; contains no list names, task contents or tokens) and debug logs:

  ```yaml
  logger:
    logs:
      custom_components.ticktick: debug
  ```

## Removal

1. Settings → Devices & services → TickTick → menu → **Delete**.
2. Remove the dashboard card from your dashboards, and the `/ticktick_files/ticktick-list-card.js` entry under Settings → Dashboards → Resources if it is still there.
3. In HACS, open TickTick → menu → **Remove**, then restart Home Assistant.
4. Optionally delete the app in the [TickTick Developer Center](https://developer.ticktick.com/manage) and the application credentials under Settings → Devices & services → Application credentials.

## Support

Found a bug or missing a feature? [Open an issue](https://github.com/Mo7t0n/ticktick-home-assistant/issues/new/choose).

## License

[GPL-3.0](LICENSE), same as the [upstream project](https://github.com/Hantick/ticktick-home-assistant).
