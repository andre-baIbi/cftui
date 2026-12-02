# language: en
Feature: Search, filters and paging
  Fuzzy search is local and instant. Status and pipeline filters are server-side
  and exact. Paging never shows a build twice.

  @SRCH-001 @high
  Scenario: Fuzzy search over 400 cached pipelines
    Given 400 pipelines are cached including "api/deploy" and "api/deploy-legacy"
    When I fuzzy search for "apdep"
    Then "api/deploy" is the first result
    And the search took less than 100 ms
    And no request is recorded

  @SRCH-001 @high
  Scenario: The "/" filter narrows the visible rows without a request
    Given pipeline "api/deploy" exists
    And pipeline "web/frontend" exists
    And the application is running
    And I typed ":pipelines"
    And the request count is noted
    When I press "/" and type "front"
    Then the table shows only "web/frontend"
    And no request is recorded

  @FLT-001 @FLT-002 @high
  Scenario: Status and pipeline filters are exact
    Given pipeline "api/deploy" has a "error" build "d1"
    And pipeline "api/deploy" has a "success" build "d2"
    And pipeline "api/deploy-legacy" has a "error" build "l1"
    And the application is running
    And I typed ":pipelines"
    When I open the pipeline "api/deploy"
    And I type ":builds failed" and press enter
    Then the last request to "/api/workflow" has "status=error"
    And the last request to "/api/workflow" uses the ID of "api/deploy"
    And the table shows only builds of "api/deploy" with status "FAILED"

  @FLT-002 @high
  Scenario: Pipeline names resolve to IDs by exact match
    Given pipeline "api/deploy" exists
    And pipeline "api/deploy-legacy" exists
    When the pipelines are loaded
    Then "api/deploy" resolves to exactly one pipeline ID

  @PAG-001 @critical
  Scenario: A new build created between pages causes no duplicates and no gaps
    Given the API holds 60 builds sorted by creation time descending
    And the page size is 25
    When I load page 1
    And a new build is created on the server
    And I load the remaining pages
    Then the combined list has no duplicate build IDs
    And every one of the 60 original builds is present

  @PAG-003 @medium
  Scenario: The end of the list is detected
    Given the API holds 30 builds sorted by creation time descending
    And the page size is 25
    When I load page 1
    And I load the remaining pages
    Then the pager reports the end of the list
    And exactly 2 requests were sent to "/api/workflow"
