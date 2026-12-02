# language: en
Feature: Views and behaviours that had no scenario yet
  Every user-visible behaviour has a scenario. These cover the remaining ones.

  @RO-009 @high
  Scenario: The api-calls view lists every request, newest first, without query strings
    Given pipeline "api/deploy" has a finished build "b1"
    And the application is running
    And I typed ":builds"
    When the application attempts a blocked request to "/api/builds/rebuild/65a1b2c3d4e5f60718293a4b"
    And I type ":api-calls" and press enter
    Then the first row of the table shows "blocked" in column "OUTCOME"
    And the first row of the table shows "/api/builds/rebuild/{oid}" in column "PATH"
    And a row shows "/api/workflow" with status "200"
    And no cell of the table contains "?"

  @RO-009 @medium
  Scenario: The api-calls view updates while it is open
    Given the application is running
    And I typed ":api-calls"
    And the row count is noted
    When the application attempts a blocked request to "/api/user/context"
    Then the table has 1 more row

  @VIEW-001 @medium
  Scenario: The who-am-i view shows account, user and key scopes, never the key
    Given the application is running
    When I type ":who-am-i" and press enter
    Then the row "account" shows "sandbox" in column "VALUE"
    And the row "user" shows "abalbi" in column "VALUE"
    And the row "key" shows "[REDACTED]" in column "VALUE"
    And the row "key scopes" shows "project, pipeline, build" in column "VALUE"

  @VIEW-001 @medium
  Scenario: Key scopes that cannot be read show as unknown
    Given "GET /api/auth/key/65a1b2c3d4e5f60718293a4b" returns 403
    And the application is running
    When I type ":who-am-i" and press enter
    Then the row "key scopes" shows "unknown" in column "VALUE"

  @PAG-004 @high
  Scenario: Moving to the last row loads the next page of builds
    Given the API holds 30 builds of pipeline "api/deploy"
    And the application is running
    And I typed ":builds"
    And the table shows 25 rows
    When I press "G"
    Then the table shows 30 rows
    And exactly 2 requests were sent to "/api/workflow" with "page" values "1, 2"

  @ERR-429 @high
  Scenario: The header shows "throttled" while the client backs off
    Given pipeline "api/deploy" has a finished build "b1"
    And "GET /api/workflow" returns 429 once and then holds the next response
    And the application is running
    When I type ":builds" and press enter
    Then the header shows "throttled"
    When the response to "/api/workflow" is released
    Then the header does not show "throttled"

  @KEY-010 @medium
  Scenario: A startup warning is shown in the status line
    Given the application starts with the warning "token file is on a Windows filesystem"
    Then the flash message contains "token file is on a Windows filesystem"

  @NAV-005 @medium
  Scenario Outline: A command argument filters the list
    Given pipeline "api/deploy" exists
    And pipeline "web/frontend" exists
    And the application is running
    When I type ":<command> <arg>" and press enter
    Then the table shows only "<row>"

    Examples:
      | command   | arg   | row      |
      | projects  | web   | web      |
      | pj        | api   | api      |
      | pipelines | front | frontend |
      | pp        | dep   | deploy   |

  @NAV-006 @medium
  Scenario: An unknown status argument is refused without a request
    Given the application is running
    And I typed ":builds"
    And the request count is noted
    When I type ":builds broken" and press enter
    Then the flash message is "unknown status 'broken' (valid: running, pending, pending-approval, success, failed, terminated)"
    And no request is recorded

  @NAV-007 @medium
  Scenario: Esc clears an active filter before it goes back
    Given pipeline "api/deploy" exists
    And pipeline "web/frontend" exists
    And the application is running
    And I typed ":pipelines"
    And I pressed "/" and typed "front"
    When I press "escape"
    Then the table shows 2 rows
    And the "pipelines" view is shown with its breadcrumb

  @NAV-008 @low
  Scenario Outline: Quit exits the application
    Given the application is running
    When I type ":<command>" and press enter
    Then the application has exited

    Examples:
      | command |
      | quit    |
      | q       |

  # State transitions driven by time: the refresh loop decides from the interval of the
  # view and from whether a visible build is still active.
  @FR-004 @high
  Scenario Outline: Views refresh on their own interval
    Given pipeline "api/deploy" has a "<status>" build "b1"
    And the application is running
    And I typed ":builds"
    And the request count to "/api/workflow" is noted
    When <seconds> seconds pass
    Then <count> new requests were sent to "/api/workflow"

    Examples:
      | status  | seconds | count |
      | running | 4       | 0     |
      | running | 5       | 1     |
      | success | 29      | 0     |
      | success | 30      | 1     |

  @FR-004 @medium
  Scenario: The steps of a finished build are not polled
    Given pipeline "api/deploy" has a finished build "b1"
    And the application is running
    And I typed ":builds"
    And I pressed "enter"
    And the request count to "/api/workflow/{b1}/context-revision" is noted
    When 60 seconds pass
    Then 0 new requests were sent to "/api/workflow/{b1}/context-revision"

  @LOG-012 @low
  Scenario: g and G move to the top and the bottom of a log
    Given pipeline "api/deploy" has a build "b1" with a log of 500 lines
    And the application is running
    And I typed ":builds"
    And I pressed "l"
    When I press "G"
    Then the log is scrolled to the bottom
    When I press "g"
    Then the log is scrolled to the top

  # Substring matches win over fuzzy matches; fuzzy is the fallback.
  @SRCH-003 @high
  Scenario Outline: The filter prefers exact substrings
    Given pipeline "api/deploy" exists
    And pipeline "api/deploy-legacy" exists
    And pipeline "data/dashboard-export" exists
    And the application is running
    And I typed ":pipelines"
    When I press "/" and type "<query>"
    Then the table shows the rows "<rows>"

    Examples:
      | query  | rows                     |
      | legacy | deploy-legacy            |
      | deploy | deploy, deploy-legacy    |
      | dshexp | dashboard-export         |
      | zzz    |                          |
