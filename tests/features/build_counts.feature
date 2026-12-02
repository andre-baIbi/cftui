# language: en
Feature: Build count per pipeline
  Inside a project, the pipelines view shows how many builds each pipeline has (all time).
  Each count costs one request (limit=1, the total comes from the response), so counts load
  in the background, only for the pipelines of the open project, and are cached for 5 min.

  Background:
    Given pipeline "api/deploy" has 3 builds
    And pipeline "api/worker" has 0 builds
    And pipeline "web/site" has 2 builds

  @PL-001 @high
  Scenario: The pipelines of a project show their build count
    Given the application is running
    When I open the row "api"
    Then the table columns are "NAME, PROJECT, TAGS, BUILDS"
    And the row "deploy" shows "3" in column "BUILDS"
    And the row "worker" shows "0" in column "BUILDS"

  @PL-002 @high
  Scenario: Counts show a placeholder until they arrive
    Given the application is running
    And the count requests are held
    When I open the row "api"
    Then the row "deploy" shows "…" in column "BUILDS"
    When the count requests are released
    Then the row "deploy" shows "3" in column "BUILDS"

  @PL-003 @high
  Scenario: One count request per pipeline of the open project, and none for other projects
    Given the application is running
    When I open the row "api"
    Then a count request with "limit=1" was sent for "api/deploy"
    And a count request with "limit=1" was sent for "api/worker"
    And no count request was sent for "web/site"

  @PL-004 @high
  Scenario: The global pipelines view has no BUILDS column and sends no count requests
    Given the application is running
    When I type ":pipelines" and press enter
    Then the table columns are "NAME, PROJECT, TAGS"
    And no count request was sent for "api/deploy"

  @PL-005 @medium
  Scenario: A response without a total shows "?"
    Given the count response for "api/deploy" has no total
    And the application is running
    When I open the row "api"
    Then the row "deploy" shows "?" in column "BUILDS"
    And the row "worker" shows "0" in column "BUILDS"

  @PL-006 @medium
  Scenario: A failed count shows "?" and the other counts still load
    Given the count request for "api/deploy" fails 3 times with status 503
    And the application is running
    When I open the row "api"
    Then the row "deploy" shows "?" in column "BUILDS"
    And the row "worker" shows "0" in column "BUILDS"

  # Boundary values around the 5-minute cache.
  @PL-007 @medium
  Scenario Outline: Counts are cached for 5 minutes
    Given the application is running
    And I opened the row "api"
    And the count requests for "api/deploy" are noted
    When <seconds> seconds pass
    Then <count> new count requests were sent for "api/deploy"

    Examples:
      | seconds | count |
      | 299     | 0     |
      | 300     | 1     |
