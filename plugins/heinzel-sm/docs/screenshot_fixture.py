"""Fictional sm answers for documentation capture only: no sm, no gh, no network, and no write runs.

The answers are the same fictional documents as tests/fixtures, inline because capture stages only docs and src.
The Runners tab reads three fictional Macs (mini, pro, air).
"""

import json
import math
import os
import runpy
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import heinzel_sm
from heinzel_sm import _models
from heinzel_sm._sm import Answer, SmClient

ANSWERS = json.loads(
    '{"why":{"queue":{"blocked":"","freeze_holder":"","held":"","merge_freeze":false,"queued":["2041","plugins #87"],"lines":["queued: 2041, plugins #87","merge freeze: off"],"red_main":{"fixed_by":[],"pinned_head":"0123456789abcdef0123456789abcdef01234567","pinned_run":9100000001,"red_batch":["1990"],"restored_label":"","restored_run":null},"stalled_with_green_checks":[],"stalls":["item 2041: green checks and unmerged for 22 min: not armed: main\'s latest run is not green; only a PR that fixes it is armed","item plugins #87: green checks and unmerged for 81 min: not armed: checks not settled","item 2041: advice: no override: main\'s failing job End-to-end web-3 (ubuntu-24.04) is not infrastructure"],"verdict":"no queue-level block recorded, but 2041: not armed: main\'s latest run is not green"},"release":{"acceptance":"","acceptance_attempt":null,"active":true,"age_minutes":18,"blockers":[],"candidate_ci":"running","checks":null,"ci_chain":[],"freeze_scope":"open","frozen":true,"ios":"","lines":["release 1.4.3 in flight: candidate CI running","merge freeze on until acceptance"],"next":"sm why 1.4.3","phase":"candidate CI","pull_request":2050,"version":"1.4.3"},"unknown":[]},"release":{"candidate":"1.4.3","lines":[],"state":{"phase":"idle"},"tails":["1.4.0 tail: NOT ACCEPTED (absorbed by 1.4.1), acceptance run -","1.4.1 tail: ACCEPTED, acceptance run 9100000101","1.4.2 tail: tail running, acceptance run 9100000102"],"trains":[]},"why 1.4.3":{"stages":[{"end":"2026-01-15T09:10:00Z","name":"candidate CI","result":"success","start":"2026-01-15T08:20:00Z"},{"end":"2026-01-15T09:11:00Z","name":"merge","result":"merged","start":"2026-01-15T09:10:00Z"},{"end":"","name":"tag and release","result":"","start":""},{"end":"","name":"PyPI","result":"","start":""},{"end":"","name":"acceptance","result":"","start":""},{"end":"","name":"Mini follow","result":"","start":""}],"status":{"active":false,"lines":[],"next":"","phase":"","version":""},"version":"1.4.3"},"why 1.4.2":{"stages":[{"end":"2026-01-15T09:10:00Z","name":"candidate CI","result":"success","start":"2026-01-15T08:20:00Z"},{"end":"2026-01-15T09:11:00Z","name":"merge","result":"merged","start":"2026-01-15T09:10:00Z"},{"end":"2026-01-15T09:20:00Z","name":"tag and release","result":"published","start":""},{"end":"","name":"PyPI","result":"","start":""},{"end":"","name":"acceptance","result":"","start":""},{"end":"2026-01-15T09:45:00Z","name":"Mini follow","result":"LIVE-OK","start":""}],"status":{"active":false,"lines":[],"next":"","phase":"","version":""},"version":"1.4.2"},"queue list":{"blocked":"","hidden":0,"last_batch":null,"lines":[],"red_main":{},"entries":[{"added":1767000000.0,"after":[],"bead":"","detail":"","exception":"","fix_forward":false,"fixes_main":false,"guarded_head":"","key":"1980","merge_sha":"","pr":"1980","repo":"example-org/heinzel","reviewed_head":"","status":"merged","wait_reason":"","ready_since":null,"waiting_since":null},{"added":1767000000.0,"after":[],"bead":"","detail":"","exception":"","fix_forward":false,"fixes_main":false,"guarded_head":"","key":"2041","merge_sha":"","pr":"2041","repo":"example-org/heinzel","reviewed_head":"","status":"queued","wait_reason":"","ready_since":null,"waiting_since":null},{"added":1767000000.0,"after":[],"bead":"","detail":"","exception":"","fix_forward":false,"fixes_main":false,"guarded_head":"","key":"plugins #87","merge_sha":"","pr":"87","repo":"example-org/heinzel-plugins","reviewed_head":"","status":"queued","wait_reason":"","ready_since":null,"waiting_since":null},{"added":1767000000.0,"after":[],"bead":"","detail":"","exception":"","fix_forward":false,"fixes_main":false,"guarded_head":"","key":"sm #12","merge_sha":"","pr":"12","repo":"example-org/steuermaschine","reviewed_head":"","status":"needs work","wait_reason":"behind main: update it, then ship the new head","ready_since":null,"waiting_since":null}],"this_host":{"name":"air","listed":true,"roles":["runner-ci"],"is_driver":false,"driver":"mini"},"stats":{"queued":2,"needs_work":1,"merged_24h":5,"merged_7d":31,"queued_to_merged_median_minutes":48.0,"blockers":["merge freeze is on"]},"eta":{"estimate":true,"basis":"median main CI 22 min, cadence 31 min","window_days":7,"total_minutes":75.0,"done_at":"","after_blockers":true,"items":[{"key":"2041","repo":"example-org/heinzel","position":1,"minutes":31.0,"at":""},{"key":"plugins #87","repo":"example-org/heinzel","position":2,"minutes":75.0,"at":""}]}},"why main":{"notes":[],"queue_state":"red","queue_would_record":{},"read_only":true,"runs":[{"conclusion":"failure","created":"2026-01-15T10:00:00Z","failing":["End-to-end web-3 (ubuntu-24.04)","CI OK"],"head":"fedcba98","run":9100000201,"status":"completed","title":"CI fedcba98"},{"conclusion":"success","created":"2026-01-15T08:00:00Z","failing":[],"head":"76543210","run":9100000200,"status":"completed","title":"CI 76543210"}]},"status --runners":{"runners":[{"name":"runner-a","labels":["self-hosted","macOS","heinzel-mac"],"status":"online","busy":true,"host":"build-mac"},{"name":"runner-b","labels":["self-hosted","macOS","heinzel-mac"],"status":"online","busy":false,"host":"build-mac"},{"name":"runner-c","labels":["self-hosted","linux"],"status":"offline","busy":false,"host":"build-linux"}],"jobs_now":[{"run":9100000301,"job":"macOS-specific tests","repo":"example-org/heinzel","label":"heinzel-mac","started":"2026-01-15T10:02:00Z","host":"build-mac"},{"run":9100000302,"job":"Lint","repo":"example-org/heinzel","label":"ubuntu-latest","started":"2026-01-15T10:03:00Z","host":""},{"run":4412,"job":"Test (macOS, CI)","repo":"example-org/heinzel","label":"heinzel-mac-ci","started":"2026-01-02T10:00:00Z","workflow":"CI","branch":"feat/x","pr":1180,"actor":"example","elapsed_minutes":4,"runner":"ghr-pro-1-20260102-100000","host":"pro"}],"jobs_24h":{"total":41,"succeeded":37,"failed":3,"cancelled":1,"jobs":[{"job":"End-to-end web-1","repo":"example-org/heinzel","label":"heinzel-mac","conclusion":"failure","started":"2026-01-15T09:00:00Z","minutes":14.5,"wait_minutes":0.4,"runner":"runner-a","hosted":false,"host":"build-mac"},{"job":"Unit","repo":"example-org/steuermaschine","label":"heinzel-mac","conclusion":"success","started":"2026-01-15T09:30:00Z","minutes":3,"wait_minutes":0.2,"runner":"runner-b","hosted":false,"host":"build-mac"},{"job":"macOS-specific tests","repo":"example-org/heinzel","label":"macos-15","runner":"GitHub Actions 12","hosted":true,"conclusion":"success","started":"2026-01-15T08:40:00Z","minutes":21.0,"wait_minutes":7.5,"host":""}]},"hosted_macos":{"queued":2,"wait_minutes_median":6,"wait_minutes_max":19},"hosts":[{"name":"mini","label":"mini","roles":["runner-ci","runner-release"],"slots":2,"availability":"gated","reasons":["memory: pressure level 1, swap used 2048 MB (limit 7800 MB), available memory 6246 MB (floor 8192 MB)"],"warnings":[],"busy_slots":0,"runners_online":2,"jobs_24h":9,"failed_24h":1,"supervisor":"up","disk_gb":212,"vms":[],"ledger_tail":[],"error":""},{"name":"pro","label":"pro","roles":["runner-ci","runner-release"],"slots":2,"availability":"busy","reasons":[],"warnings":[],"busy_slots":2,"runners_online":2,"jobs_24h":14,"failed_24h":0,"supervisor":"up","disk_gb":180,"vms":[{"name":"vm-1","age_minutes":12,"job":"macOS-specific tests"},{"name":"vm-2","age_minutes":3,"job":"Test (macOS)"}],"ledger_tail":[],"error":""},{"name":"air","label":"air","roles":["runner-ci"],"slots":2,"availability":"offline","reasons":["ssh unreachable"],"warnings":[],"busy_slots":0,"runners_online":0,"jobs_24h":0,"failed_24h":0,"supervisor":"","disk_gb":null,"vms":[],"ledger_tail":[],"error":"ssh unreachable"}],"waits":{"hosted":{"median_minutes":6.5,"p90_minutes":17,"jobs":64},"self_hosted":{"median_minutes":0.3,"p90_minutes":1.2,"jobs":212}},"speed_7d":{"hosted":{"wait_median_minutes":6.5,"run_median_minutes":24,"runs":31},"self_hosted":{"wait_median_minutes":0.3,"run_median_minutes":11,"runs":148}}},"status --activity":{"prs":{"merged_today":4,"merged_week":21,"opened_today":6,"opened_week":25,"open":{"ready":3,"needs_work":2,"held":1,"draft":1},"repos":[{"repo":"example-org/heinzel","merged_today":3,"merged_week":15,"opened_today":4,"opened_week":17,"ready":2,"needs_work":1,"held":1},{"repo":"example-org/heinzel-plugins","merged_today":1,"merged_week":4,"opened_today":1,"opened_week":5,"ready":1,"needs_work":1,"held":0},{"repo":"example-org/steuermaschine","merged_today":0,"merged_week":2,"opened_today":1,"opened_week":3,"ready":0,"needs_work":0,"held":0}],"open_list":[{"repo":"example-org/heinzel","number":412,"title":"Show the forecast as a chart","state":"ready","url":"https://github.com/example-org/heinzel/pull/412","age_hours":5},{"repo":"example-org/heinzel","number":409,"title":"Keep the menu bar width on narrow screens","state":"needs work","why":"CI red: web tests","url":"https://github.com/example-org/heinzel/pull/409","age_hours":30},{"repo":"example-org/heinzel-plugins","number":88,"title":"Add a tides plugin","state":"needs work","why":"Sonar: 2 new issues","url":"https://github.com/example-org/heinzel-plugins/pull/88","age_hours":12},{"repo":"example-org/heinzel","number":405,"title":"Rework the settings search","state":"held","why":"held for the release","url":"https://github.com/example-org/heinzel/pull/405","age_hours":70}]},"beads":{"opened_today":5,"closed_today":4,"opened_week":19,"closed_week":22,"open_by_priority":{"P0":0,"P1":3,"P2":14,"P3":9},"open_by_kind":{"bug":8,"feature":11,"chore":4,"documentation":3},"oldest_urgent":{"id":"ex7q2","priority":1,"title":"Widgets flicker after waking from sleep","age_days":6},"repos":[{"repo":"example-org/heinzel","open":19,"opened_today":4,"closed_today":3},{"repo":"example-org/heinzel-plugins","open":7,"opened_today":1,"closed_today":1}]},"trend":[{"date":"2026-01-02","merged":3,"beads_closed":2},{"date":"2026-01-03","merged":5,"beads_closed":4},{"date":"2026-01-04","merged":2,"beads_closed":3},{"date":"2026-01-05","merged":0,"beads_closed":1},{"date":"2026-01-06","merged":0,"beads_closed":0},{"date":"2026-01-07","merged":6,"beads_closed":5},{"date":"2026-01-08","merged":4,"beads_closed":6},{"date":"2026-01-09","merged":7,"beads_closed":4},{"date":"2026-01-10","merged":5,"beads_closed":3},{"date":"2026-01-11","merged":3,"beads_closed":2},{"date":"2026-01-12","merged":1,"beads_closed":2},{"date":"2026-01-13","merged":0,"beads_closed":1},{"date":"2026-01-14","merged":8,"beads_closed":7},{"date":"2026-01-15","merged":4,"beads_closed":5}]}}'
)
ANSWERS["status --runners"]["golden_latest"] = "hz-golden-v7"
# A day on which the program passes its tests and nobody holds the queue: the same day the Flow tab tells.
ANSWERS["why main"].update(queue_state="green")
ANSWERS["why main"]["runs"][0].update(conclusion="success", failing=[])
ANSWERS["why"]["queue"].update(
    red_main={},
    verdict="",
    stalls=["item plugins #87: green checks and unmerged for 81 min: not armed: checks not settled"],
)
ANSWERS["queue list"]["stats"]["blockers"] = []
# As many pull requests as the Flow tab has changes: about a hundred a day.
_prs = ANSWERS["status --activity"]["prs"]
for _where in (_prs, *_prs["repos"]):
    _where.update({key: _where[key] * times for key, times in {"merged_today": 12, "merged_week": 16}.items()})
    _where.update({key: _where[key] * times for key, times in {"opened_today": 12, "opened_week": 14}.items()})
for _day in ANSWERS["status --activity"]["trend"]:
    _day["merged"] *= 12
ANSWERS["queue list"]["eta"]["after_blockers"] = False
ANSWERS["status --metrics"] = json.loads(
    '{"due":"due 2026-12-15 15:30 Europe/Berlin","read_at":"2026-06-10T10:00:00Z","merged_7d":12,"unknown":[],"goals":[{"key":"g1","label":"G1","title":"request to RC published (signed for Mac and iOS TestFlight)","unit":"min","target":30.0,"stretch":20.0,"latest":41.0,"median5":28.0,"median10":28.0,"n":2,"met":true,"stretch_met":false,"due":"2026-12-15 15:30","due_at":"2026-12-15T15:30:00+01:00","samples":[{"id":"v1.4.3","start":"2026-06-10T09:00:00Z","end":"2026-06-10T09:41:00Z","minutes":41.0,"value":null,"complete":true,"note":""},{"id":"v1.4.2","start":"2026-06-09T09:00:00Z","end":"2026-06-09T09:28:00Z","minutes":28.0,"value":null,"complete":true,"note":""},{"id":"v1.4.1","start":"2026-06-08T09:00:00Z","end":"2026-06-08T09:25:00Z","minutes":25.0,"value":null,"complete":false,"note":"waiting for TestFlight"}],"notes":["request time not measured yet: the clock starts when the release pull request opens, not when the ticket is created"],"window_24h":[],"window_1h":[],"medians":{"7d":41.0,"30d":45.0,"90d":null}},{"key":"g2","label":"G2","title":"plugin merge to installable (wheel on PyPI)","unit":"min","target":10.0,"stretch":5.0,"latest":6.0,"median5":6.0,"median10":6.0,"n":1,"met":true,"stretch_met":false,"due":"2026-12-15 15:30","due_at":"2026-12-15T15:30:00+01:00","samples":[{"id":"heinzel-demo 0.2.0 (#9)","start":"2026-06-10T08:00:00Z","end":"2026-06-10T08:06:00Z","minutes":6.0,"value":null,"complete":true,"note":""}],"notes":[],"window_24h":[],"window_1h":[],"medians":{"7d":6.0,"30d":6.0,"90d":null}},{"key":"g3","label":"G3","title":"VM utilization (VM-minutes in a job / VM-minutes up)","unit":"%","target":70.0,"stretch":null,"latest":48.5,"median5":30.2,"median10":34.0,"n":2,"met":false,"stretch_met":null,"due":"2026-12-15 15:30","due_at":"2026-12-15T15:30:00+01:00","samples":[{"id":"hour Wed 10:00","start":"2026-06-10T08:00:00Z","end":"2026-06-10T09:00:00Z","minutes":200.0,"value":55.0,"complete":true,"note":"110.0 of 200.0 VM-minutes in a job"}],"notes":["working hours 07:00-23:00 Europe/Berlin only"],"window_24h":[{"host":"alpha","up_minutes":800.0,"job_minutes":550.0,"utilization":68.8,"idle_core_minutes":1000.0},{"host":"total","up_minutes":1600.0,"job_minutes":776.0,"utilization":48.5,"idle_core_minutes":3296.0}],"window_1h":[{"host":"total","up_minutes":100.0,"job_minutes":42.0,"utilization":42.0,"idle_core_minutes":232.0}]}],"metrics":[{"key":"lead","label":"1","title":"request to RC published (median of last 10)","unit":"min","better":"lower","value":54.6,"week":54.6,"target":20.0,"n":10,"met":false,"trend":"flat","stages":[{"name":"CI","minutes":37.5},{"name":"wait for merge","minutes":0.8},{"name":"merge to published","minutes":8.1}],"not_measured":["PyPI upload","TestFlight upload"],"note":"10 of the last 10 releases have a release pull request"},{"key":"open_to_merge","label":"2","title":"PR open to merge (24 h median)","unit":"min","better":"lower","value":33.4,"week":55.6,"target":15.0,"n":31,"met":false,"trend":"better","stages":[],"not_measured":[],"note":""},{"key":"green_to_merged","label":"3","title":"green to merged (24 h median)","unit":"min","better":"lower","value":3.9,"week":5.7,"target":2.0,"n":23,"met":false,"trend":"better","stages":[],"not_measured":[],"note":""},{"key":"ci_runs","label":"4","title":"CI runs per merged PR (24 h mean)","unit":"runs","better":"lower","value":1.0,"week":1.0,"target":1.3,"n":24,"met":true,"trend":"flat","stages":[],"not_measured":[],"note":"a lower bound"},{"key":"merged_per_day","label":"5","title":"merged PRs per 24 h","unit":"per day","better":"higher","value":31.0,"week":21.7,"target":30.0,"n":31,"met":true,"trend":"better","stages":[],"not_measured":[],"note":""},{"key":"rcs_per_day","label":"5b","title":"RCs per 24 h","unit":"per day","better":"higher","value":5.0,"week":2.4,"target":8.0,"n":5,"met":false,"trend":"better","stages":[],"not_measured":[],"note":""}]}'
)
ANSWERS["status --releases"] = json.loads(
    '{"contract":1,"since":"2026-01-06","read_at":"2026-01-15T10:00:00Z","builds_last_hour":3,"builds_target":4.0,"channels":[{"name":"Dev","version":"1.5.0rc47","published_at":"2026-01-15T08:52:00Z","age_hours":1.22,"url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc47","note":""},{"name":"Beta","version":null,"published_at":null,"age_hours":null,"url":null,"note":"no release candidate under a plain number yet"},{"name":"Stable","version":"1.4.2","published_at":"2026-01-14T09:45:00Z","age_hours":24.3,"url":"https://github.com/example-org/heinzel/releases/tag/v1.4.2","note":""}],"results":[{"key":"lead_time_dev","name":"Lead time to Dev","unit":"min","better":"lower","target":15.0,"window":"24 h","value":24.0,"slowest_tenth":58.0,"n":18,"met":false,"trend":"better","days":[{"date":"2026-01-06","value":96,"n":6},{"date":"2026-01-07","value":81,"n":6},{"date":"2026-01-08","value":74,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":62,"n":6},{"date":"2026-01-12","value":410,"n":6},{"date":"2026-01-13","value":44,"n":6},{"date":"2026-01-14","value":31,"n":6},{"date":"2026-01-15","value":24,"n":6}],"cases":[{"id":"#412","title":"feat(web): show the forecast as a chart","url":"https://github.com/example-org/heinzel/pull/412","at":"2026-01-15T09:41:00Z","value":22.0,"unit":"","note":"in 1.5.0rc47","figures":{},"worse":[]},{"id":"#409","title":"fix(menu): keep the width on narrow screens","url":"https://github.com/example-org/heinzel/pull/409","at":"2026-01-15T09:02:00Z","value":58.0,"unit":"","note":"in 1.5.0rc46","figures":{},"worse":[]}],"note":"1 merged change waits, the oldest for 9 min","gap":"","next_step":"shorten the longest part in the bar below"},{"key":"builds_per_hour","name":"Builds per hour","unit":"per working hour","better":"higher","target":4.0,"window":"today","value":3.1,"slowest_tenth":null,"n":9,"met":false,"trend":"better","days":[{"date":"2026-01-06","value":0.6,"n":6},{"date":"2026-01-07","value":0.8,"n":6},{"date":"2026-01-08","value":0.9,"n":6},{"date":"2026-01-09","value":0,"n":0},{"date":"2026-01-10","value":0,"n":0},{"date":"2026-01-11","value":1.2,"n":6},{"date":"2026-01-12","value":1.4,"n":6},{"date":"2026-01-13","value":2.0,"n":6},{"date":"2026-01-14","value":2.6,"n":6},{"date":"2026-01-15","value":3.1,"n":6}],"cases":[{"id":"1.5.0rc47","title":"","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc47","at":"2026-01-15T09:41:00Z","value":null,"unit":"","note":"","figures":{},"worse":[]}],"note":"07:00 to 23:00, Europe/Berlin","gap":"","next_step":"cut sooner after each merge, and let builds overlap"},{"key":"lead_time_stable","name":"Lead time to Stable","unit":"h","better":"lower","target":48.0,"window":"7 days","value":31.0,"slowest_tenth":47.0,"n":42,"met":true,"trend":"better","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":70,"n":6},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":52,"n":6},{"date":"2026-01-11","value":null,"n":0},{"date":"2026-01-12","value":44,"n":6},{"date":"2026-01-13","value":null,"n":0},{"date":"2026-01-14","value":31,"n":6},{"date":"2026-01-15","value":null,"n":0}],"cases":[],"note":"6 merged changes wait, the oldest for 0.8 days","gap":"","next_step":""},{"key":"candidates_released","name":"Candidates that became a release","unit":"%","better":"higher","target":null,"window":"14 days","value":75.0,"slowest_tenth":null,"n":4,"met":null,"trend":"unknown","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":100,"n":6},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":0,"n":0},{"date":"2026-01-11","value":null,"n":0},{"date":"2026-01-12","value":100,"n":6},{"date":"2026-01-13","value":null,"n":0},{"date":"2026-01-14","value":100,"n":6},{"date":"2026-01-15","value":null,"n":0}],"cases":[{"id":"1.4.3","title":"","url":"","at":"","value":null,"unit":"","note":"undecided","figures":{},"worse":[]},{"id":"1.4.2","title":"","url":"","at":"","value":null,"unit":"","note":"release","figures":{},"worse":[]}],"note":"","gap":"","next_step":""},{"key":"bugs_on_stable","name":"Bugs that reached Stable","unit":"P0 or P1","better":"lower","target":0.0,"window":"7 days","value":1.0,"slowest_tenth":null,"n":1,"met":false,"trend":"better","days":[{"date":"2026-01-06","value":1,"n":1},{"date":"2026-01-07","value":0,"n":0},{"date":"2026-01-08","value":2,"n":2},{"date":"2026-01-09","value":0,"n":0},{"date":"2026-01-10","value":0,"n":0},{"date":"2026-01-11","value":0,"n":0},{"date":"2026-01-12","value":1,"n":1},{"date":"2026-01-13","value":0,"n":0},{"date":"2026-01-14","value":0,"n":0},{"date":"2026-01-15","value":0,"n":0}],"cases":[{"id":"ex7q2","title":"Widgets flicker after waking from sleep","url":"","at":"2026-01-12T08:00:00Z","value":26.0,"unit":"h","note":"found on 1.4.1, fixed in 1.4.2","figures":{},"worse":[]}],"note":"reported by a person","gap":"","next_step":"add the missing test to what a candidate must pass"},{"key":"stable_fix_hours","name":"Hours until fixed on Stable","unit":"h","better":"lower","target":4.0,"window":"14 days","value":null,"slowest_tenth":null,"n":0,"met":null,"trend":"unknown","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":null,"n":0},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":null,"n":0},{"date":"2026-01-12","value":null,"n":0},{"date":"2026-01-13","value":null,"n":0},{"date":"2026-01-14","value":null,"n":0},{"date":"2026-01-15","value":null,"n":0}],"cases":[],"note":"","gap":"no release has fixed one in the last 14 days","next_step":""},{"key":"open_bugs","name":"Open bugs","unit":"open","better":"lower","target":null,"window":"now","value":9.0,"slowest_tenth":null,"n":9,"met":null,"trend":"better","days":[{"date":"2026-01-06","value":16,"n":16},{"date":"2026-01-07","value":15,"n":15},{"date":"2026-01-08","value":17,"n":17},{"date":"2026-01-09","value":17,"n":17},{"date":"2026-01-10","value":17,"n":17},{"date":"2026-01-11","value":14,"n":14},{"date":"2026-01-12","value":13,"n":13},{"date":"2026-01-13","value":12,"n":12},{"date":"2026-01-14","value":10,"n":10},{"date":"2026-01-15","value":9,"n":9}],"cases":[{"id":"ex9k4","title":"The search field loses its text","url":"","at":"","value":6.2,"unit":"days","note":"P1","figures":{},"worse":[]}],"note":"today 1 new, 2 closed; oldest P0 or P1: 6.2 days","gap":"","next_step":""},{"key":"hz_performance","name":"hz itself: start time","unit":"ms","better":"lower","target":null,"window":"1.5.0rc47 on mini","value":1510.0,"slowest_tenth":null,"n":1,"met":false,"trend":"worse","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":null,"n":0},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":1010,"n":6},{"date":"2026-01-11","value":1020,"n":6},{"date":"2026-01-12","value":1015,"n":6},{"date":"2026-01-13","value":1030,"n":6},{"date":"2026-01-14","value":1025,"n":6},{"date":"2026-01-15","value":1510,"n":6}],"cases":[{"id":"1.5.0rc47 on mini","title":"","url":"","at":"","value":null,"unit":"","note":"worse than 1.4.2: cli_start_ms","figures":{"cli_start_ms":1510.0,"web_rss_mb":112.0},"worse":["cli_start_ms"]}],"note":"worse than 1.4.2: cli_start_ms","gap":"","next_step":"find the change that made it slower"}],"levers":[{"key":"first_try","name":"PR checks green at the first try","unit":"%","better":"higher","target":90.0,"window":"2026-01-15","value":83.0,"slowest_tenth":null,"n":24,"met":false,"trend":"better","days":[{"date":"2026-01-06","value":61,"n":6},{"date":"2026-01-07","value":64,"n":6},{"date":"2026-01-08","value":70,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":72,"n":6},{"date":"2026-01-12","value":75,"n":6},{"date":"2026-01-13","value":81,"n":6},{"date":"2026-01-14","value":79,"n":6},{"date":"2026-01-15","value":83,"n":6}],"cases":[{"id":"9100000301","title":"feat/forecast","url":"","at":"","value":null,"unit":"","note":"own: tests/unit/forecast_test.py::test_axis","figures":{},"worse":[]}],"note":"missed: 3 own, 1 flaky","gap":"","next_step":"own: run the full suite before the push"},{"key":"tested_twice","name":"Minutes testing the same tree twice","unit":"min","better":"lower","target":0.0,"window":"24 h","value":38.0,"slowest_tenth":null,"n":3,"met":false,"trend":"better","days":[{"date":"2026-01-06","value":180,"n":6},{"date":"2026-01-07","value":175,"n":6},{"date":"2026-01-08","value":190,"n":6},{"date":"2026-01-09","value":20,"n":6},{"date":"2026-01-10","value":0,"n":0},{"date":"2026-01-11","value":160,"n":6},{"date":"2026-01-12","value":140,"n":6},{"date":"2026-01-13","value":90,"n":6},{"date":"2026-01-14","value":52,"n":6},{"date":"2026-01-15","value":38,"n":6}],"cases":[{"id":"9100000200","title":"CI 76543210","url":"","at":"","value":14.0,"unit":"","note":"push on main","figures":{},"worse":[]}],"note":"wall time of CI runs","gap":"","next_step":"let main accept the pull request\'s proof of the same tree"},{"key":"runner_wait","name":"Waiting for a Mac runner","unit":"min","better":"lower","target":1.0,"window":"24 h","value":0.4,"slowest_tenth":8.0,"n":212,"met":true,"trend":"unknown","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":null,"n":0},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":null,"n":0},{"date":"2026-01-12","value":null,"n":0},{"date":"2026-01-13","value":null,"n":0},{"date":"2026-01-14","value":null,"n":0},{"date":"2026-01-15","value":0.4,"n":6}],"cases":[{"id":"mini","title":"","url":"","at":"","value":36.0,"unit":"%","note":"percent of the offered VM time in a job, 24 h","figures":{},"worse":[]}],"note":"busy: mini 36 %","gap":"","next_step":""},{"key":"flaky_tests","name":"Flaky tests","unit":"tests","better":"lower","target":0.0,"window":"14 days","value":null,"slowest_tenth":null,"n":0,"met":null,"trend":"unknown","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":null,"n":0},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":null,"n":0},{"date":"2026-01-12","value":null,"n":0},{"date":"2026-01-13","value":null,"n":0},{"date":"2026-01-14","value":null,"n":0},{"date":"2026-01-15","value":null,"n":0}],"cases":[],"note":"","gap":"the ledger of the local suite has not begun yet","next_step":""},{"key":"faults_before_build","name":"Faults found before a build","unit":"%","better":"higher","target":null,"window":"14 days","value":71.0,"slowest_tenth":null,"n":31,"met":null,"trend":"better","days":[{"date":"2026-01-06","value":50,"n":6},{"date":"2026-01-07","value":55,"n":6},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":60,"n":6},{"date":"2026-01-11","value":58,"n":6},{"date":"2026-01-12","value":66,"n":6},{"date":"2026-01-13","value":70,"n":6},{"date":"2026-01-14","value":68,"n":6},{"date":"2026-01-15","value":71,"n":6}],"cases":[],"note":"22 before, 9 after","gap":"","next_step":""}],"time_parts":[{"name":"PR checks","minutes":11.0,"n":42},{"name":"waiting for merge","minutes":1.5,"n":42},{"name":"cut","minutes":3.2,"n":30},{"name":"focused checks","minutes":4.1,"n":30},{"name":"signing","minutes":3.6,"n":30},{"name":"publishing","minutes":0.4,"n":30}],"longest_part":"PR checks","marks":[{"date":"2026-01-11","text":"builds are cut from their own branch","at":""},{"date":"2026-01-15","text":"the cut runs on GitHub alone","at":"2026-01-15T08:20:00Z"}],"unknown":[],"tokens":{"approximate":true,"gap":"","since":"2026-01-06","weights":"weighted by list price (15 Jan 2026): 1 = one new input token of the large model; there output counts 5, a cache read 0.05","weighted":148.0,"plain":{"new input":0.2,"cache writes":31.0,"cache reads":1210.0,"output":7.4},"roles":{"building":61.0,"reviewing":22.0,"coordinating":14.0,"other":3.0},"unattributed":27.0,"headline":[{"key":"tokens_per_bead","name":"Tokens per closed issue","unit":"M tokens","better":"lower","target":null,"window":"7 days","value":1.4,"slowest_tenth":null,"n":88,"met":null,"trend":"better","days":[{"date":"2026-01-06","value":2.6,"n":6},{"date":"2026-01-07","value":2.4,"n":6},{"date":"2026-01-08","value":2.1,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":1.9,"n":6},{"date":"2026-01-12","value":1.7,"n":6},{"date":"2026-01-13","value":1.5,"n":6},{"date":"2026-01-14","value":1.2,"n":6},{"date":"2026-01-15","value":1.1,"n":6}],"cases":[],"note":"all work of the week except coordination, divided by 88 closed issues","gap":"","next_step":"see the ten most expensive issues"},{"key":"coordination_per_build","name":"Coordination per build","unit":"M tokens","better":"lower","target":null,"window":"7 days","value":0.62,"slowest_tenth":null,"n":34,"met":null,"trend":"worse","days":[{"date":"2026-01-06","value":0.3,"n":6},{"date":"2026-01-07","value":0.35,"n":6},{"date":"2026-01-08","value":0.4,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":0.42,"n":6},{"date":"2026-01-12","value":0.5,"n":6},{"date":"2026-01-13","value":0.6,"n":6},{"date":"2026-01-14","value":0.71,"n":6},{"date":"2026-01-15","value":0.74,"n":6}],"cases":[],"note":"divided by 34 builds","gap":"","next_step":"let sm do what the coordinator still does by hand"}],"measures":[{"key":"tokens_bead_median","name":"Work on one closed issue","unit":"M tokens","better":"lower","target":null,"window":"7 days","value":0.9,"slowest_tenth":null,"n":41,"met":null,"trend":"better","days":[{"date":"2026-01-06","value":1.4,"n":6},{"date":"2026-01-07","value":1.2,"n":6},{"date":"2026-01-08","value":1.3,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":1.0,"n":6},{"date":"2026-01-12","value":0.9,"n":6},{"date":"2026-01-13","value":0.8,"n":6},{"date":"2026-01-14","value":0.9,"n":6},{"date":"2026-01-15","value":0.7,"n":6}],"cases":[{"id":"size s","title":"","url":"","at":"","value":0.4,"unit":"","note":"median of 22 closed issues","figures":{},"worse":[]},{"id":"size m","title":"","url":"","at":"","value":1.3,"unit":"","note":"median of 15 closed issues","figures":{},"worse":[]},{"id":"size l","title":"","url":"","at":"","value":4.8,"unit":"","note":"median of 4 closed issues","figures":{},"worse":[]}],"note":"median; the work of 41 of 88 closed issues is known","gap":"","next_step":""},{"key":"tokens_per_pr","name":"Tokens per merged pull request","unit":"M tokens","better":"lower","target":null,"window":"7 days","value":1.9,"slowest_tenth":null,"n":65,"met":null,"trend":"flat","days":[{"date":"2026-01-06","value":2.0,"n":6},{"date":"2026-01-07","value":1.9,"n":6},{"date":"2026-01-08","value":2.1,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":1.8,"n":6},{"date":"2026-01-12","value":1.9,"n":6},{"date":"2026-01-13","value":2.0,"n":6},{"date":"2026-01-14","value":1.9,"n":6},{"date":"2026-01-15","value":1.8,"n":6}],"cases":[],"note":"","gap":"","next_step":""},{"key":"tokens_per_build","name":"Tokens per build","unit":"M tokens","better":"lower","target":null,"window":"7 days","value":4.4,"slowest_tenth":null,"n":34,"met":null,"trend":"better","days":[{"date":"2026-01-06","value":9.1,"n":6},{"date":"2026-01-07","value":8.0,"n":6},{"date":"2026-01-08","value":7.2,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":6.0,"n":6},{"date":"2026-01-12","value":5.1,"n":6},{"date":"2026-01-13","value":4.6,"n":6},{"date":"2026-01-14","value":4.0,"n":6},{"date":"2026-01-15","value":3.8,"n":6}],"cases":[],"note":"","gap":"","next_step":""},{"key":"tokens_per_candidate","name":"Tokens per release candidate","unit":"M tokens","better":"lower","target":null,"window":"since the records begin","value":21.0,"slowest_tenth":null,"n":3,"met":null,"trend":"unknown","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":null,"n":0},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":24.0,"n":6},{"date":"2026-01-11","value":null,"n":0},{"date":"2026-01-12","value":19.0,"n":6},{"date":"2026-01-13","value":null,"n":0},{"date":"2026-01-14","value":21.0,"n":6},{"date":"2026-01-15","value":null,"n":0}],"cases":[],"note":"","gap":"","next_step":""},{"key":"tokens_per_release","name":"Tokens per release","unit":"M tokens","better":"lower","target":null,"window":"since the records begin","value":38.0,"slowest_tenth":null,"n":2,"met":null,"trend":"unknown","days":[{"date":"2026-01-06","value":null,"n":0},{"date":"2026-01-07","value":null,"n":0},{"date":"2026-01-08","value":null,"n":0},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":null,"n":0},{"date":"2026-01-12","value":41.0,"n":6},{"date":"2026-01-13","value":null,"n":0},{"date":"2026-01-14","value":35.0,"n":6},{"date":"2026-01-15","value":null,"n":0}],"cases":[],"note":"","gap":"","next_step":""},{"key":"tokens_dear_models","name":"Share of Opus and Fable","unit":"%","better":"lower","target":null,"window":"7 days","value":64.0,"slowest_tenth":null,"n":5210,"met":null,"trend":"better","days":[{"date":"2026-01-06","value":82,"n":6},{"date":"2026-01-07","value":80,"n":6},{"date":"2026-01-08","value":77,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":71,"n":6},{"date":"2026-01-12","value":68,"n":6},{"date":"2026-01-13","value":66,"n":6},{"date":"2026-01-14","value":61,"n":6},{"date":"2026-01-15","value":60,"n":6}],"cases":[{"id":"building: large model","title":"","url":"","at":"","value":41.0,"unit":"%","note":"60.7 M tokens in 2100 calls","figures":{},"worse":[]},{"id":"reviewing: small model","title":"","url":"","at":"","value":12.0,"unit":"%","note":"17.8 M tokens in 1900 calls","figures":{},"worse":[]}],"note":"","gap":"","next_step":""},{"key":"tokens_review_round","name":"One review round","unit":"M tokens","better":"lower","target":null,"window":"7 days","value":0.5,"slowest_tenth":null,"n":52,"met":null,"trend":"flat","days":[{"date":"2026-01-06","value":0.5,"n":6},{"date":"2026-01-07","value":0.5,"n":6},{"date":"2026-01-08","value":0.6,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":0.5,"n":6},{"date":"2026-01-12","value":0.5,"n":6},{"date":"2026-01-13","value":0.4,"n":6},{"date":"2026-01-14","value":0.5,"n":6},{"date":"2026-01-15","value":0.5,"n":6}],"cases":[],"note":"median; 1.6 rounds per reviewed pull request (31 named); blocking findings are not recorded as numbers","gap":"","next_step":""},{"key":"tokens_lost","name":"Stopped or started again","unit":"%","better":"lower","target":null,"window":"7 days","value":3.1,"slowest_tenth":null,"n":4,"met":null,"trend":"flat","days":[{"date":"2026-01-06","value":2,"n":6},{"date":"2026-01-07","value":4,"n":6},{"date":"2026-01-08","value":3,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":3,"n":6},{"date":"2026-01-12","value":3,"n":6},{"date":"2026-01-13","value":4,"n":6},{"date":"2026-01-14","value":3,"n":6},{"date":"2026-01-15","value":2,"n":6}],"cases":[],"note":"","gap":"","next_step":""},{"key":"tokens_cached","name":"Read from cache","unit":"%","better":"higher","target":null,"window":"7 days","value":96.0,"slowest_tenth":null,"n":0,"met":null,"trend":"flat","days":[{"date":"2026-01-06","value":95,"n":6},{"date":"2026-01-07","value":96,"n":6},{"date":"2026-01-08","value":96,"n":6},{"date":"2026-01-09","value":null,"n":0},{"date":"2026-01-10","value":null,"n":0},{"date":"2026-01-11","value":96,"n":6},{"date":"2026-01-12","value":97,"n":6},{"date":"2026-01-13","value":96,"n":6},{"date":"2026-01-14","value":96,"n":6},{"date":"2026-01-15","value":96,"n":6}],"cases":[],"note":"","gap":"","next_step":""}],"versions":[{"version":"1.5.0rc47","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc47","published_at":"2026-01-15T09:41:00Z","cutting":0.4,"contents":1.8,"changes":1,"changes_known":1},{"version":"1.5.0rc46","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc46","published_at":"2026-01-15T08:52:00Z","cutting":0.7,"contents":3.1,"changes":2,"changes_known":1},{"version":"1.5.0rc45","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc45","published_at":"2026-01-15T07:40:00Z","cutting":0.5,"contents":null,"changes":1,"changes_known":0},{"version":"1.4.3","kind":"candidate","url":"https://github.com/example-org/heinzel/releases/tag/v1.4.3","published_at":"2026-01-14T19:00:00Z","cutting":1.9,"contents":14.0,"changes":8,"changes_known":7},{"version":"1.5.0rc44","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc44","published_at":"2026-01-14T16:10:00Z","cutting":0.6,"contents":null,"changes":1,"changes_known":0},{"version":"1.4.2","kind":"release","url":"https://github.com/example-org/heinzel/releases/tag/v1.4.2","published_at":"2026-01-14T09:45:00Z","cutting":2.4,"contents":17.0,"changes":11,"changes_known":11},{"version":"1.5.0rc43","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc43","published_at":"2026-01-13T15:00:00Z","cutting":0.5,"contents":0.0,"changes":0,"changes_known":0},{"version":"1.5.0rc42","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc42","published_at":"2026-01-13T11:00:00Z","cutting":0.8,"contents":4.4,"changes":2,"changes_known":2},{"version":"1.5.0rc41","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc41","published_at":"2026-01-12T15:00:00Z","cutting":0.9,"contents":2.0,"changes":1,"changes_known":1},{"version":"1.5.0rc40","kind":"build","url":"https://github.com/example-org/heinzel/releases/tag/v1.5.0rc40","published_at":"2026-01-12T09:00:00Z","cutting":0.7,"contents":1.1,"changes":1,"changes_known":1}],"beads":[{"id":"ex7q2","title":"Widgets flicker after waking from sleep","size":"m","status":"closed","tokens":6.1,"building":4.2,"reviewing":1.9,"other":0.0},{"id":"ex9k4","title":"The search field loses its text","size":"s","status":"in_progress","tokens":3.3,"building":3.3,"reviewing":0.0,"other":0.0}]}}'
)
# G3 over a working day: one sample per hour (newest first, as sm lists them), three Macs, one of them off.
_g3 = next(goal for goal in ANSWERS["status --metrics"]["goals"] if goal["key"] == "g3")
_busy = (12.0, 0.0, 31.0, 55.0, 64.0, 18.0, 0.0, 9.0, 42.0, 71.0, 38.0, 2.0)
_g3["samples"] = [
    {
        "id": f"hour Wed {9 + i:02d}:00",
        "start": f"2026-06-10T{7 + i:02d}:00:00Z",
        "end": f"2026-06-10T{8 + i:02d}:00:00Z",
        "minutes": 240.0,
        "value": value,
        "complete": True,
        "note": f"{value * 2.4:.1f} of 240.0 VM-minutes in a job",
    }
    for i, value in reversed(list(enumerate(_busy)))
]
_g3["notes"] = [
    "working hours 07:00-23:00 Europe/Berlin only; idle core-minutes at 4 cores per VM (setting status_vm_cores); "
    "a slot is offered while its host's runner service is up and no gate (AC, idle, memory, drain, offline) holds it"
]
_g3["window_24h"] = [
    {"host": "mini", "up_minutes": 1310.0, "job_minutes": 262.0, "utilization": 20.0, "idle_core_minutes": 6123.0},
    {"host": "pro", "up_minutes": 1297.0, "job_minutes": 208.0, "utilization": 16.0, "idle_core_minutes": 6450.0},
    {"host": "air", "up_minutes": 0.0, "job_minutes": 0.0, "utilization": 0.0, "idle_core_minutes": 1312.0},
    {"host": "total", "up_minutes": 2607.0, "job_minutes": 470.0, "utilization": 17.0, "idle_core_minutes": 13884.0},
]
_g3.update(latest=17.0, median5=31.0, median10=26.0)
# Golden VM images: mini is one behind, pro is current, air has a confirmed stopped supervisor.
for host in ANSWERS["status --runners"]["hosts"]:
    if host["name"] == "air":
        # The error badge in this scene needs a confirmed outage, not an inconclusive probe.
        host.update(error="", supervisor="down", reasons=[], warnings=[])
    if host["name"] in ("mini", "pro"):
        image = "hz-golden-v6" if host["name"] == "mini" else "hz-golden-v7"
        host["golden"] = image
        for vm in host["vms"]:
            vm["golden"] = image
# The Overview reads each live release's time from `sm release` and its stage times from `sm why VERSION`.
ANSWERS["release"].update(
    live="1.4.2",
    state={"live": "1.4.2", "phase": "idle"},
    tail_rows=[
        {"version": version, "state": state, "live_at": live_at, "absorbed_by": "", "acceptance_run": ""}
        for version, state, live_at in (
            ("1.3.9", "ACCEPTED", "2026-01-09T09:00:00Z"),
            ("1.4.0", "NOT ACCEPTED", ""),
            ("1.4.1", "ACCEPTED", "2026-01-12T12:00:00Z"),
            ("1.4.2", "tail running", "2026-01-15T09:45:00Z"),
        )
    ],
)
for version, day, started in (
    ("1.3.9", 9, "07:40"),
    ("1.4.0", 10, "15:05"),
    ("1.4.1", 12, "10:50"),
    ("1.4.2", 15, "07:45"),
):
    hour, minute = map(int, started.split(":"))
    at = datetime(2026, 1, day, hour, minute, tzinfo=UTC).timestamp()
    stages = []
    for name, minutes in (("candidate CI", 42), ("merge", 1), ("tag and release", 27), ("PyPI", 2), ("acceptance", 11)):
        stages.append(
            {
                "name": name,
                "result": "success",
                "start": datetime.fromtimestamp(at, UTC).isoformat(),
                "end": datetime.fromtimestamp(at + minutes * 60, UTC).isoformat(),
            }
        )
        at += minutes * 60
    ANSWERS[f"why {version}"] = {"stages": stages}
READ_AT = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)

# Published releases and merged pull requests: the history the three galleries read.
RELEASED = [
    ("heinzel", f"v1.{minor}.{patch}", day, hour)
    for minor, patch, day, hour in (
        (3, 7, 2, 11),
        (3, 8, 3, 15),
        (3, 9, 9, 9),
        (4, 0, 10, 16),
        (4, 1, 12, 12),
        (4, 2, 15, 9),
    )
]
RELEASED += [("steuermaschine", f"v0.{n}.0", day, 14) for n, day in enumerate((5, 8, 11, 13, 14), 20)]
RELEASED += [("heinzel-plugins", f"tides/v0.{n}.0", day, 17) for n, day in enumerate((4, 9, 10, 14), 11)]
_BEADS = ANSWERS["status --activity"]["beads"]
_BEADS["open_by_kind"]["bug"] = 9
_BEADS["open_bugs_by_priority"] = {"P0": 1, "P1": 2, "P2": 4, "P3": 2}  # the history's last day
_BEADS["bug_history"] = [
    {
        "date": (date(2026, 1, 15) - timedelta(days=89 - n)).isoformat(),
        "P0": min(1, n // 60),
        "P1": n // 30,
        "P2": 2 + n // 40,
        "P3": 1 + n // 70,
    }
    for n in range(90)
]
_BEADS["bug_history_note"] = "rebuilt from the tracker's created and closed times"
# contract 2 of the bead part: the tracker named, read, the bugs split by status, bugs opened and closed per day
_BEADS.update(contract=2, tracker="beads", read=True)
_BEADS["bugs_by_status"] = {
    "open": {"P0": 0, "P1": 1, "P2": 3, "P3": 2},
    "in_progress": {"P0": 1, "P1": 1, "P2": 1, "P3": 0},
    "blocked": {"P0": 0, "P1": 0, "P2": 0, "P3": 0},
}
for _n, _day in enumerate(_BEADS["bug_history"]):
    _day.update(opened=_n % 3, closed=(_n + 1) % 4 // 2)
ANSWERS["status --activity"]["releases"] = [
    {"repo": f"example-org/{repo}", "tag": tag, "published_at": f"2026-01-{day:02d}T{hour:02d}:30:00Z", "url": ""}
    for repo, tag, day, hour in RELEASED
]
# Core RC publications over the Overview's last 24 hours, oldest first.
_rc_hours = (1, 0, 0, 1, 2, 1, 0, 1, 0, 0, 0, 0, 0, 1, 0, 1, 2, 3, 4, 2, 3, 1, 2, 3)
_rc_number = 0
for _hour, _count in enumerate(_rc_hours):
    for _slot in reversed(range(_count)):
        _rc_number += 1
        _tag = f"v1.4.3rc{_rc_number}"
        _published = READ_AT - timedelta(hours=23 - _hour, minutes=5 + 13 * _slot)
        ANSWERS["status --activity"]["releases"].append(
            {
                "repo": "example-org/heinzel",
                "tag": _tag,
                "published_at": _published.isoformat(),
                "url": f"https://github.com/example-org/heinzel/releases/tag/{_tag}",
            }
        )
        ANSWERS[f"why {_tag.removeprefix('v')}"] = {
            "stages": [
                {
                    "name": "candidate CI",
                    "result": "success",
                    "start": (_published - timedelta(minutes=31 + _slot)).isoformat(),
                    "end": (_published - timedelta(minutes=4)).isoformat(),
                },
                {
                    "name": "tag and release",
                    "result": "published",
                    "start": (_published - timedelta(minutes=3)).isoformat(),
                    "end": _published.isoformat(),
                },
            ]
        }
# Three or more exact request/publication pairs put the prediction on a measured clock.
for row in ANSWERS["status --activity"]["releases"]:
    tag = row["tag"]
    if not tag.startswith("v1.4.3rc"):
        continue
    published = datetime.fromisoformat(row["published_at"])
    ANSWERS[f"why {tag[1:]}"]["newest"] = {
        "version": tag[1:], "tag": tag, "published": True, "published_at": published.isoformat(),
        "start_kind": "request", "start": (published - timedelta(minutes=30)).isoformat(),
    }
_previous = "1.5.0rc47"
_current = "1.5.0rc48"
ANSWERS["status --metrics"]["rc"] = {"newest": {"version": _previous, "published": True, "accepted": True}}
ANSWERS["why"]["release"].update(version=_current, ios=f"ios: v{_current} TestFlight upload accepted")
ANSWERS["release"].update(candidate=_current, candidate_requested_at=(READ_AT - timedelta(minutes=18)).isoformat())
ANSWERS[f"why {_current}"] = {"version": _current, "stages": []}
ANSWERS["status --activity"]["prs"]["merged_list"] = [
    {"repo": f"example-org/{repo}", "number": number, "title": title, "url": "", "merged_at": f"2026-01-{at}:00Z"}
    for repo, number, title, at in (
        ("heinzel", 411, "Show tides in the calendar", "15T08:05"),
        ("heinzel", 408, "Keep the reply box on screen", "14T16:40"),
        ("steuermaschine", 11, "Say why a pull request waits", "14T11:00"),
        ("heinzel", 404, "Faster start on a phone", "12T09:10"),
        ("steuermaschine", 9, "Count slots per Mac", "11T10:00"),
        ("heinzel", 398, "Quieter notifications at night", "10T11:30"),
    )
]

# Active checkouts and assignments use the same bead keys as the queue.
_factory_work = [
    {
        "bead": "ex4m8",
        "phase": "review",
        "worktree": "pro:/demo/heinzel-ex4m8",
        "branch": "feat/ex4m8-forecast-chart",
        "title": "Show the forecast as a chart",
        "repo": "example-org/heinzel",
        "agent": "Aster",
        "pr": 412,
    },
    {
        "bead": "ex7q2",
        "phase": "building",
        "worktree": "pro:/demo/heinzel-ex7q2",
        "branch": "fix/ex7q2-widget-wake",
        "title": "Widgets flicker after waking from sleep",
        "repo": "example-org/heinzel",
        "agent": "Rowan",
    },
    {
        "bead": "ex6t1",
        "phase": "review",
        "worktree": "mini:/demo/heinzel-plugins-ex6t1",
        "branch": "feat/ex6t1-tides",
        "title": "Add a tides plugin",
        "repo": "example-org/heinzel-plugins",
        "pr": 88,
    },
    {
        "bead": "ex3r5",
        "phase": "review",
        "worktree": "pro:/demo/heinzel-ex3r5",
        "branch": "release/1.4.3",
        "title": "Cut Core 1.4.3",
        "repo": "example-org/heinzel",
        "pr": 2050,
    },
]
ANSWERS["status --activity"]["prs"]["open_list"].append(
    {
        "repo": "example-org/heinzel",
        "number": 2050,
        "title": "Cut Core 1.4.3",
        "state": "draft",
        "url": "https://github.com/example-org/heinzel/pull/2050",
        "age_hours": 0.3,
    }
)
ANSWERS["work stats --by worktree"] = {"open": 26, "building": _factory_work}
ANSWERS["work agents list"] = {
    "agents": [
        {
            "agent": "Aster",
            "bead": "ex4m8",
            "state": "review",
            "role": "builder",
            "activity": "Address chart accessibility feedback",
            "pr": 412,
            "repo": "example-org/heinzel",
        },
        {
            "agent": "Rowan",
            "bead": "ex7q2",
            "state": "building",
            "role": "builder",
            "activity": "Trace refresh events after sleep",
            "repo": "example-org/heinzel",
        },
        {
            "agent": "Linden",
            "parent": "Aster",
            "bead": "ex4m8",
            "state": "review",
            "role": "reviewer",
            "activity": "Check forecast chart keyboard navigation",
        },
        {
            "agent": "Sorrel",
            "parent": "Rowan",
            "bead": "ex7q2",
            "state": "building",
            "role": "tester",
            "activity": "Check when refresh resumes after wake",
        },
    ],
}
for _item, _number, _repo, _state in (
    (_factory_work[0], 412, "heinzel", "ready"),
    (_factory_work[2], 88, "heinzel-plugins", "needs work"),
    (_factory_work[3], 2050, "heinzel", "draft"),
):
    ANSWERS["queue list"]["entries"].append(
        {
            "key": str(_number) if _repo == "heinzel" else f"plugins #{_number}",
            "repo": f"example-org/{_repo}",
            "pr": str(_number),
            "bead": _item["bead"],
            "branch": _item["branch"],
            "status": _state,
            "added": (READ_AT - timedelta(hours=2)).timestamp(),
        }
    )

# Each Mac's sizes and a day of VM slots.
SIZES = {"mini": (10, 24.0, 3), "pro": (18, 48.0, 6), "air": (10, 32.0, 3)}
for host in ANSWERS["status --runners"]["hosts"]:
    cores, gigabytes, vm_cpu = SIZES[host["name"]]
    host.update(cores=cores, mem_gb=gigabytes, vm_cpu=vm_cpu, vm_mem_gb=7.0, history=[])
    for quarter in range(96):
        hours = 10.25 + quarter / 4  # the chart ends now, at 10:05
        wave = 0.5 - 0.5 * math.cos((hours - 3) / 24 * 4 * math.pi)  # two busy stretches, quiet at three and at noon
        ripple = 0.5 + 0.5 * math.sin(quarter * 1.7 + len(host["name"])) * math.cos(quarter * 0.6)
        open_slots = 1 if host["name"] == "mini" and 18 <= hours % 24 < 21 else 2
        used = round(open_slots * min(1.0, 0.25 + wave * 0.6 + ripple * 0.35), 2)
        busy = round(used * min(1.0, 0.35 + ripple * 0.3 + wave * 0.45), 2)
        at = datetime.fromtimestamp(datetime(2026, 1, 14, 10, 15, tzinfo=UTC).timestamp() + quarter * 900, UTC)
        point = {"at": at.isoformat(), "slots": 2, "available": open_slots, "used": used, "busy": busy}
        if host["name"] != "air":  # air's sampler records neither CPU nor memory pressure: its chart has no overlay
            most = 46.0 if host["name"] == "mini" else 38.0
            point.update(cpu_busy=round(min(100.0, 9.0 + most * busy + 8 * ripple), 1), cpu_from="idle")
            short = host["name"] == "mini" and busy > 1.2  # noqa: PLR2004 - more than one VM at work
            point.update(
                pressure_warn=round(busy / 2.5, 2) if short else 0.0,
                pressure_critical=0.12 if short and busy > 1.75 else 0.0,
            )
        host["history"].append(point)
    if host["name"] != "air":
        cpu = sorted(p["cpu_busy"] for p in host["history"])
        warn = sum(p["pressure_warn"] for p in host["history"]) / 96
        critical = sum(p["pressure_critical"] for p in host["history"]) / 96
        host["usage"] = {
            "samples": 1440,
            "slots_open": round(sum(p["available"] for p in host["history"]) / 96, 2),
            "vms_busy": round(sum(p["busy"] for p in host["history"]) / 96, 2),
            "cpu_busy_avg": round(sum(cpu) / 96, 1),
            "cpu_busy_p95": cpu[91],
            "cpu_from": "idle",
            "pressure_normal": round(1 - warn - critical, 3),
            "pressure_warn": round(warn, 3),
            "pressure_critical": round(critical, 3),
        }


# Thirty days of performance samples for the same three Macs: Pro and Mini have the newest test version, the
# Air does not yet. The Air sleeps at night and joined two days ago; 1.5.0rc46 starts slower on the Pro; every ninth is busy.
FIGURES = {
    "cli_start_ms": 1900.0,
    "cli_start_cpu_ms": 1450.0,
    "cli_op_ms": 2600.0,
    "api_p50_ms": 1.6,
    "api_p95_ms": 2.9,
    "web_rss_mb": 148.0,
    "daemon_rss_mb": 46.0,
    "web_cpu_pct": 0.9,
    "daemon_cpu_pct": 1.4,
}
HOSTS = {
    "pro": (1.0, 0),
    "mini": (0.72, 0),
    "air": (1.25, 1344),
}  # its speed, and the first half hour it was measured
VERSIONS = {
    "pro": ((0, "1.4.0"), (420, "1.4.1rc1"), (700, "1.4.1"), (980, "1.4.2"), (1180, "1.5.0rc46"), (1392, "1.5.0rc47")),
    "mini": ((0, "1.4.0"), (712, "1.4.1"), (1002, "1.4.2"), (1392, "1.5.0rc47")),
    "air": ((0, "1.4.1"), (1400, "1.4.2")),
}


def performance_sample(name, turn):
    """One fictional sample: a steady figure with a small repeating wobble, never a random one."""
    speed, first = HOSTS[name]
    at = READ_AT - timedelta(minutes=30 * (1439 - turn) + 4)
    if turn < first or (name == "air" and at.hour < 6) or (name == "mini" and 1290 <= turn < 1312):
        return None
    version = [label for start, label in VERSIONS[name] if turn >= start][-1]
    busy = turn % 9 == 4 and turn % 4 == 0
    wobble = 1 + ((turn * 37) % 23 - 11) / 260 + (0.55 if busy else 0)
    figures = {key: round(value * speed * wobble, 2) for key, value in FIGURES.items()}
    if version == "1.5.0rc46":
        figures.update(
            {key: round(figures[key] * 1.32, 2) for key in ("cli_start_ms", "cli_start_cpu_ms", "cli_op_ms")}
        )
    if name == "pro":
        figures["web_rss_mb"] = round(figures["web_rss_mb"] + (turn % 280) / 14, 1)
    missing = {}
    if any(turn == start for start, _ in VERSIONS[name]):
        reason = "the hz service restarted since the previous sample"
        figures.update(web_cpu_pct=None, daemon_cpu_pct=None)
        missing = {"web_cpu_pct": reason, "daemon_cpu_pct": reason}
    return {
        "time": at.isoformat(),
        "host": name,
        "hz_version": version,
        "channel": "dev",
        "load_1m": 14.2 if busy else 2.1,
        "cores": 10,
        "high_load": busy,
        **figures,
        "missing": missing,
    }


PINNED = "hz was installed from a file or folder on this computer, not from a release, so it doesn't update itself."
ANSWERS["status --performance"] = {
    "read_at": READ_AT.isoformat(),
    "source": "pro",
    "interval_minutes": 30,
    "days": 30,
    "problem": "",
    "hosts": [
        {"host": name, "attempted_at": READ_AT.isoformat(), "error": "", "updates": name != "mini"}
        | {"updates_at": READ_AT.isoformat(), "updates_since": "2026-01-15T07:12:00+00:00", "updates_changed": True}
        | {"updates_why": PINNED if name == "mini" else ""}
        for name in HOSTS
    ],
    "samples": [row for turn in range(1440) for name in HOSTS if (row := performance_sample(name, turn))],
}


# A busy made-up day for the Flow tab, from the same generator the tests use.
_made_up = runpy.run_path(str(Path(__file__).with_name("flow_fixture.py")))
ANSWERS["flow"] = _made_up["flow"]("busy", READ_AT)
ANSWERS["flow --hours 168"] = _made_up["week"]("busy", READ_AT)
for days in (1, 90):
    ANSWERS[f"flow --history --days {days}"] = _made_up["history"]("busy", READ_AT, days)
# The Macs run the VMs the flow names, so a job on Machines opens the story of its change; the Mini lacks memory for more.
_items = {item["key"]: item for item in ANSWERS["flow"]["items"]}
for host in ANSWERS["status --runners"]["hosts"]:
    if host["name"] == "air":
        continue
    _vms = [one for one in ANSWERS["flow"]["workers"] if one["kind"] == "vm" and one["place"].lower() == host["name"]]
    host.update(
        availability="busy",
        busy_slots=len(_vms),
        vms=[
            {
                "name": one["key"].removeprefix("vm:"),
                "age_minutes": round((READ_AT - datetime.fromisoformat(one["since"])).total_seconds() / 60),
                "job": f"CI / {one['note']}  pull_request refs/pull/{_items[one['doing']]['pr']}/merge  by mira  run 77",
                "golden": host["golden"],
            }
            for one in _vms
        ],
    )


def ask(self, args, *, stdin=None):
    return Answer(ANSWERS[" ".join(args)], None, READ_AT)


# The gallery has the same retained reports as a workspace that already ran its snapshot round.
def saved_report(self, *args):
    data = ANSWERS.get(" ".join(args))
    return Answer(data, None, READ_AT) if data is not None else None


SmClient._recalled = lambda self, args: (self._clock(), answer) if (answer := saved_report(self, *args)) else None
SmClient.saved = saved_report
SmClient._ask = ask
_models.version = lambda _: ""  # the gallery must not change with every release: no version in the header
heinzel_sm.now = lambda: READ_AT  # the cards say "just now" in every capture
os.environ.setdefault("HZ_SM__READ_FROM", "sm")
sys.argv = ["hz", *sys.argv[1:]]
runpy.run_module("heinzel", run_name="__main__")
