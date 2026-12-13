# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                          |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|---------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| src/heinzel\_plugin\_tools/\_\_init\_\_.py    |        0 |        0 |        0 |        0 |    100% |           |
| src/heinzel\_plugin\_tools/\_\_main\_\_.py    |        2 |        2 |        0 |        0 |      0% |       3-5 |
| src/heinzel\_plugin\_tools/\_presentation.py  |       87 |       11 |       36 |        6 |     83% |35-36, 44, 50, 61, 71, 79-82, 194 |
| src/heinzel\_plugin\_tools/audit.py           |       53 |        2 |       20 |        2 |     95% |   12, 144 |
| src/heinzel\_plugin\_tools/capture.py         |      905 |       64 |      408 |       59 |     90% |35, 88, 90-\>86, 149-\>148, 172, 177, 194, 201, 205, 212, 215, 222, 230, 238, 245, 248, 251, 267, 269, 273, 286, 288-290, 298, 311, 315-316, 374, 376, 446, 459, 549, 591-\>603, 594-597, 615-617, 618-\>exit, 697-698, 706, 803-804, 805-\>807, 850, 854, 862, 887, 933, 1003, 1198, 1302, 1303-\>1263, 1371-1372, 1396-\>1395, 1472-\>1476, 1577, 1580, 1588, 1591, 1593, 1597, 1638, 1640, 1644, 1646, 1649-\>1654, 1675-\>1682, 1680, 1687 |
| src/heinzel\_plugin\_tools/capture\_host.py   |       85 |        6 |       38 |        7 |     89% |32-\>exit, 41, 53, 68, 72, 88, 109 |
| src/heinzel\_plugin\_tools/capture\_linux.py  |      295 |       19 |      112 |       15 |     91% |145-156, 206, 274, 318, 322, 334-\>315, 358, 409, 473, 489, 493-495, 500, 508, 522-\>524, 529, 532 |
| src/heinzel\_plugin\_tools/capture\_scene.py  |       31 |       18 |        8 |        1 |     36% | 28-45, 49 |
| src/heinzel\_plugin\_tools/capture\_worker.py |      104 |       15 |       52 |       15 |     81% |13, 33, 43, 50, 58, 61, 78, 91, 94, 105, 118, 123, 127, 149, 156 |
| src/heinzel\_plugin\_tools/cli.py             |      923 |       27 |      422 |       30 |     96% |39-40, 192-\>189, 467, 566-\>560, 668-\>670, 693-\>exit, 750, 756-\>758, 765, 768, 781, 810, 865, 1143, 1160, 1168, 1171-\>1175, 1189, 1202, 1214, 1217-\>1221, 1366, 1368, 1454, 1456, 1617-\>1624, 1638-1639, 1659, 1661, 1663-1665, 1707 |
| src/heinzel\_plugin\_tools/focused\_policy.py |      133 |       10 |       54 |        8 |     89% |291, 294, 309-310, 318, 320, 341, 366, 388-389 |
| src/heinzel\_plugin\_tools/installation.py    |      111 |        1 |       18 |        3 |     97% |56-\>58, 59, 125-\>119 |
| src/heinzel\_plugin\_tools/planning.py        |       23 |        0 |        4 |        0 |    100% |           |
| src/heinzel\_plugin\_tools/privacy.py         |      137 |        6 |       48 |        4 |     95% |94, 109, 134, 137, 188-189 |
| src/heinzel\_plugin\_tools/publishing.py      |      310 |       11 |      164 |        7 |     95% |141, 237, 290-\>294, 315, 436-\>440, 444-447, 462-465 |
| src/heinzel\_plugin\_tools/vendor.py          |      539 |       19 |      304 |       21 |     95% |178, 190, 197, 201, 204, 247, 251, 286, 299, 320, 360, 365, 515, 518, 539, 558, 585-\>587, 667-\>670, 682, 727, 858 |
| **TOTAL**                                     | **3738** |  **211** | **1688** |  **178** | **92%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2Fhelmut-hoffer-von-ankershoffen%2Fheinzel-plugins%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.