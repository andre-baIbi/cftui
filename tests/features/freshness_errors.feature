# language: en
Feature: Freshness and error handling
  Data on screen always says how old it is. A failed refresh never looks fresh.

  Background:
    Given pipeline "api/deploy" has a finished build "b1"

  @FR-001 @critical
  Scenario: A successful refresh updates the timestamp to the second
    Given the clock is "2026-12-02T10:15:07-03:00"
    When the builds view refreshes successfully
    Then the builds view title shows "updated 10:15:07"
    And the header shows "last success 10:15:07"

  @FR-002 @critical
  Scenario: A refresh fails after a previous success
    Given the clock is "2026-12-02T10:15:07-03:00"
    And the builds view refreshed successfully
    And the clock is "2026-12-02T10:15:37-03:00"
    When the next builds refresh fails with status 503 after retries
    Then the builds view still shows the data from "10:15:07"
    And the builds view title shows "STALE · updated 10:15:07 · 30s ago"
    And the builds view title shows "503 Service Unavailable"

  @FR-003 @high
  Scenario: Data older than three refresh intervals is marked stale
    Given the clock is "2026-12-02T10:00:00-03:00"
    And the builds view refreshed successfully
    When the clock is "2026-12-02T10:01:31-03:00"
    Then the builds view title shows "STALE · updated 10:00:00 · 91s ago"

  @ERR-401 @high
  Scenario: Invalid or revoked key
    Given "GET /api/user" returns 401
    When the client asks who I am
    Then the error message is "API key invalid or revoked"
    And exactly 1 request was sent to "/api/user"

  @ERR-403 @high
  Scenario: 403 is reported honestly and not retried
    Given "GET /api/pipelines" returns 403
    When the client lists pipelines
    Then the error message is "Forbidden: missing permission or key restricted by rate limiting"
    And exactly 1 request was sent to "/api/pipelines"

  @ERR-429 @critical
  Scenario: 429 backs off with increasing waits and recovers
    Given "GET /api/workflow" returns 429 twice and then 200
    When the client lists builds
    Then the builds are returned
    And exactly 3 requests were sent to "/api/workflow"
    And the waits between attempts increase
    And the throttle indicator was on while waiting and is off after success

  @ERR-429 @high
  Scenario: 429 honors Retry-After
    Given "GET /api/workflow" returns 429 with "Retry-After: 7" and then 200
    When the client lists builds
    Then the client waited 7 seconds before retrying

  @ERR-5XX @high
  Scenario Outline: Transient server errors are retried with a cap
    Given "GET /api/workflow" returns <code> 3 times
    When the client lists builds
    Then exactly 3 requests were sent to "/api/workflow"
    And the error message starts with "<code>"

    Examples:
      | code |
      | 502  |
      | 503  |
      | 504  |
      | 520  |
      | 530  |

  @ERR-TO @high
  Scenario: Request timeouts are retried and then reported
    Given "GET /api/workflow" times out 3 times
    When the client lists builds
    Then exactly 3 requests were sent to "/api/workflow"
    And the error message starts with "timeout"
