# Changelog

## 0.9.22

Heinzel uses Google's confirmation directly for an empty Doc or Sheet in My Drive and checks the first scheduled occurrence of a private series. An ambiguous rate error no longer causes a second write. If the creation reply is lost, check Google before trying again.

## 0.9.21

A Heinzel can create a recurring Google Calendar event, move one occurrence and undo its changes. With a compatible Heinzel version, you can also create Drive files and edit Docs, slides and text. Start a spreadsheet with a table or change one plain-text cell at a time. Undoing an append clears the cell and leaves the row.

## 0.9.20

Your mail from Google comes about five times sooner: Heinzel reads up to six mails at a time instead of one after the other. What it reads, in which order and how many stays the same.

## 0.9.19

A private Google account has no working locations, so the calendar no longer offers to set one. An account whose administrator has them switched off hears it in one plain sentence, and the offer goes away until you sign in again. The offer goes away with the first Heinzelmännchen version that asks the connector; older versions show it as before, with the plain sentence.

## 0.9.18

Heinzel can read one calendar event again by itself. A Heinzelmännchen version that asks for it does so before it answers an invitation more than a few days ahead, and shows the new time first when the meeting has moved. With older Heinzelmännchen versions the Calendar stays as it was.

## 0.9.17

With Heinzelmännchen 0.9.79, a meeting that is in several of your Google calendars (your own, a team calendar, a colleague's you can see) shows once, and a colleague's working location no longer shows as yours. With older Heinzelmännchen versions the Calendar stays as it was.

## 0.9.16

With Heinzelmännchen 0.9.79, each calendar event carries its own time zone, so a colleague's day off set from 00:00 to 00:00 in their zone shows as an all-day entry on its date instead of hours, and never counts as a meeting. Events marked as free in Google Calendar say so, and Heinzel no longer counts them as meetings. With older Heinzelmännchen versions the Calendar stays as it was.

## 0.9.15

With Heinzelmännchen 0.9.77, your Google Calendar working location shows as a marker on its day (home, an office or a place you named) instead of an all-day event, and you can change a day's working location from the calendar when Heinzel may write your calendar. Events you colored in Google Calendar, with one of its classic colors or your own custom colors, show their color. With older Heinzelmännchen versions the Calendar stays as it was.

## 0.9.14

Calendar events now carry what the Heinzel menu bar window shows on a meeting card (calendar contract 2): each guest's answer (accepted, declined, maybe, no answer) and whether they are optional, the booked rooms, the invitation's notes as plain text (cut at 2000 characters), and whether the event is private. A private or confidential event passes no notes and says so. The adapter also gives the Google Calendar web addresses of the day and week. Cores before 0.9.73 get the events as before.

## 0.9.13

With Heinzelmännchen 0.9.75, Calendar events say what they are: a regular meeting, focus time, out of office, a working location (with its place), a birthday or an event from Gmail. Google Tasks due in the shown days appear as all-day tasks when your Google sign-in allows reading tasks. With older Heinzelmännchen versions the Calendar stays as it was.

## 0.9.12

System health (Doctor) now says the Google sign-in expired when Google refused a read, instead of reporting Google as up; it stays that way until a newer sign-in or a working read.

## 0.9.11

In Heinzelmännchen 0.9.56, the weekly Calendar can show your readable Google calendars together, including shared calendars such as Family. All calendars are selected initially and you can choose which ones to show.

## 0.9.10

Google setup opens the consent page and offers one prompt for the default read/write permissions.
Signing in again refreshes an older Google access-token cache and checks that Calendar can read your events when requested.

## 0.9.9

Requires Python 3.15; relocked.

## 0.9.8

Search your Google Docs, Sheets and Slides from Heinzel: the documents adapter finds files whose name or text contains your words (Drive full-text search, trashed files left out), with the title, link and, when Drive has one, a short description. It reads only and asks for no new Google grant. Whether Drive matches the text inside files under today's read-only Drive grant is not yet proven; if Drive refuses, the search says it needs broader Drive access (see the README).
A Docs, Sheets, Slides or Drive link now goes to Google when other document sources, such as Confluence, are connected too. Search and link routing need Heinzelmännchen 0.9.43 or later; on older versions everything else works as before.

## 0.9.7

Sign in to Google from Heinzel, without a terminal: the plugin declares its sign-in (Heinzelmännchen ADR 0136), so `hz system connector connect google` runs `gws auth login` asking for exactly the grants needed. The first sign-in reads your Docs and calendar; mail only when you read mail from Google or allow it; a change only when you allow it; never Google Cloud access. Finish it on the computer Heinzel runs on.
Errors about the sign-in are plain sentences that name `hz setup google`, without Google's scope addresses.
Needs Heinzelmännchen 0.9.30 or later.

## 0.9.6

Start gws when Heinzel runs as a background service: gws installed with npm under Homebrew needs `node`, which a short service PATH lacked, so the Calendar pane said gws gave no version. gws now runs with its own folder and Homebrew's (`/opt/homebrew/bin`, `/usr/local/bin`) after PATH, and Heinzel finds gws there too.
Say plainly what is wrong when gws can't be found, can't start or gives no version: where Heinzel looked, and the one next step.

## 0.9.5

Relock against Core 0.9.40. The mail-review and schedule journeys send from the personal conversation's Send button, which replaced Queue message in Core 0.9.40.

## 0.9.4

Relock opentelemetry-api to 1.45.2 (CVE-2026-126360).

## 0.9.3

Ask separately, in two plain lines, before the sign-in requests Docs write access (`documents`); reads keep working without it.
Log the consent step with structured fields (`google.setup.step.start` and `.outcome`).

## 0.9.2

Add connected reads for mail, calendar and files with item identity, so a helper wakes only on something new.
Add reviewed draft insertion into existing Google Docs and Slides, with exact owner approval and revision preconditions.
Add marked draft appends and human-edit capture for the selected tab of an existing Google Doc.
Sheets writes, file creation and existing Slides sections remain refused by the captured-write contract.
Require published Heinzel 0.9.16 for the captured read, write and draft-append APIs.
Declare the Slides API host and request its read-only scope during normal login; existing users must explicitly re-consent to add Slides reads.

## 0.9.1

Move this plugin to its independent repository project for the Heinzel 0.9.1 plugin contract.
Own its dependencies, tests and artifacts; consume public contracts without concrete provider dependencies.

Earlier history: the heinzel repository before 0.9.
