# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                          |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|---------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| src/heinzel\_plugin\_tools/\_\_init\_\_.py    |        0 |        0 |        0 |        0 |    100% |           |
| src/heinzel\_plugin\_tools/\_\_main\_\_.py    |        2 |        2 |        0 |        0 |      0% |       3-5 |
| src/heinzel\_plugin\_tools/\_failures.py      |       41 |        0 |        8 |        0 |    100% |           |
| src/heinzel\_plugin\_tools/\_presentation.py  |       87 |       11 |       36 |        6 |     83% |35-36, 44, 50, 61, 71, 79-82, 194 |
| src/heinzel\_plugin\_tools/audit.py           |       53 |        2 |       20 |        2 |     95% |   12, 144 |
| src/heinzel\_plugin\_tools/capture.py         |      930 |       64 |      410 |       59 |     91% |37, 90, 92-\>88, 151-\>150, 174, 179, 196, 203, 207, 214, 217, 224, 232, 240, 247, 250, 253, 269, 271, 275, 288, 290-292, 300, 313, 317-318, 386, 388, 458, 471, 561, 604-\>617, 607-610, 632-634, 635-\>exit, 714-715, 723, 820-821, 822-\>824, 867, 871, 879, 904, 950, 1064, 1259, 1358, 1359-\>1319, 1427-1428, 1452-\>1451, 1528-\>1532, 1633, 1636, 1644, 1647, 1649, 1653, 1694, 1696, 1700, 1702, 1705-\>1710, 1731-\>1738, 1736, 1743 |
| src/heinzel\_plugin\_tools/capture\_host.py   |       85 |        6 |       38 |        7 |     89% |32-\>exit, 41, 53, 68, 72, 88, 109 |
| src/heinzel\_plugin\_tools/capture\_linux.py  |      294 |       19 |      110 |       15 |     91% |145-156, 206, 274, 317, 321, 333-\>314, 357, 408, 472, 488, 492-494, 499, 507, 521-\>523, 528, 531 |
| src/heinzel\_plugin\_tools/capture\_scene.py  |       31 |       18 |        8 |        1 |     36% | 28-45, 49 |
| src/heinzel\_plugin\_tools/capture\_worker.py |      104 |       15 |       52 |       15 |     81% |13, 33, 43, 50, 58, 61, 78, 91, 94, 105, 118, 123, 127, 149, 156 |
| src/heinzel\_plugin\_tools/cli.py             |      931 |       27 |      422 |       30 |     96% |39-40, 192-\>189, 467, 566-\>560, 668-\>670, 693-\>exit, 750, 756-\>758, 765, 768, 781, 819, 874, 1152, 1169, 1177, 1180-\>1184, 1198, 1211, 1223, 1226-\>1230, 1375, 1377, 1463, 1465, 1626-\>1633, 1647-1648, 1668, 1670, 1672-1674, 1716 |
| src/heinzel\_plugin\_tools/focused\_policy.py |      133 |       10 |       54 |        8 |     89% |291, 294, 309-310, 318, 320, 341, 366, 388-389 |
| src/heinzel\_plugin\_tools/installation.py    |      111 |        1 |       18 |        3 |     97% |56-\>58, 59, 125-\>119 |
| src/heinzel\_plugin\_tools/planning.py        |       23 |        0 |        4 |        0 |    100% |           |
| src/heinzel\_plugin\_tools/privacy.py         |      137 |        6 |       48 |        4 |     95% |94, 109, 134, 137, 188-189 |
| src/heinzel\_plugin\_tools/publishing.py      |      310 |       11 |      164 |        7 |     95% |141, 237, 290-\>294, 315, 436-\>440, 444-447, 462-465 |
| src/heinzel\_plugin\_tools/vendor.py          |      539 |       19 |      304 |       21 |     95% |178, 190, 197, 201, 204, 247, 251, 286, 299, 320, 360, 365, 515, 518, 539, 558, 585-\>587, 667-\>670, 682, 727, 858 |
| **TOTAL**                                     | **3811** |  **211** | **1696** |  **178** | **93%** |           |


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