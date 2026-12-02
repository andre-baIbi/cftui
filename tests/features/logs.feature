# language: en
Feature: Build logs
  A finished build has one step-ordered, searchable log. A running build shows its
  steps; its log appears when it finishes (no live streaming in v1).

  @LOG-001 @critical
  Scenario: Full log of a finished build is step-ordered and delimited
    Given pipeline "api/deploy" exists
    And build "b1" of "api/deploy" finished with steps "main_clone", "build", "test"
    And the log JSON lists the steps out of order
    And the application is running
    And I typed ":builds"
    When I press "l"
    Then I see one log view with step banners "main_clone", "build", "test" in that order
    And every log line of every step is present exactly once

  @LOG-002 @medium
  Scenario: Per-step log from the steps view
    Given pipeline "api/deploy" exists
    And build "b1" of "api/deploy" finished with steps "main_clone", "build", "test"
    And the application is running
    And I typed ":builds"
    When I press "enter"
    And I open the step "build"
    Then the log view shows only the lines of step "build"

  @LOG-004 @high
  Scenario: Search within the full log
    Given pipeline "api/deploy" exists
    And build "b1" of "api/deploy" finished with steps "main_clone", "build", "test"
    And the application is running
    And I typed ":builds"
    And I pressed "l"
    When I search the log for "ERROR"
    Then the flash message is "/ERROR: 3 matches"
    And the current match is the first "ERROR" line
    When I press "n"
    Then the current match is the second "ERROR" line

  @LOG-008 @high
  Scenario: Unsafe terminal sequences are stripped and colors kept
    Given a log line with a red color, an OSC 52 clipboard write, a cursor move and a bell
    When the line is sanitized
    Then the red color sequence is kept
    And the OSC 52, cursor-move and bell sequences are removed
    And the visible text is unchanged

  @LOG-009 @low
  Scenario: A build with no log lines shows an empty state
    Given pipeline "api/deploy" exists
    And build "b1" of "api/deploy" finished with no log lines
    And the application is running
    And I typed ":builds"
    When I press "l"
    Then the log view shows "(this build has no log lines)"

  @LOG-011 @high
  Scenario: A running build shows step progress without live log streaming
    Given pipeline "api/deploy" has a "running" build "r1"
    And the application is running
    And I typed ":builds"
    When I press "enter"
    Then the steps view lists "main_clone" and "build"
    When I press "l"
    Then the log view says "full log available when the build finishes"
    When the build "r1" finishes and its log is published
    And I press "r"
    Then the log view shows the step banner "build"
    And no request to a Firebase or websocket endpoint is recorded

  @LOG-005 @perf
  Scenario: A 100 MB log stays usable
    Given pipeline "api/deploy" exists
    And build "big" of "api/deploy" finished with a 100 MB log across 5 steps
    And the application is running
    And I typed ":builds"
    When I open the full log and measure
    Then the first screen of log lines is visible within 6 seconds
    And jumping to the end responds within 1 second
    And searching for "ERROR" reports the match count within 5 seconds
