# language: en
Feature: Read + write mode
  cftui starts read-only. :read-write (rw) enables changes for the session after a
  confirmation, shows a banner the whole time, and every change still asks for
  confirmation with a summary of what will be sent. :read-only (ro) goes back.

  Background:
    Given pipeline "z_old_1/sandbox" has the variables "A=1, B=2"
    And pipeline "z_old_1/sandbox" has a git trigger "on-push" on "acme/app"
    And the application is running

  @RW-001 @critical
  Scenario: cftui starts read-only
    Then the header shows "[RO]"
    And the write banner is hidden
    And write mode is off

  @RW-002 @critical
  Scenario: Enabling writes asks for confirmation and then shows a banner
    When I type ":read-write" and press enter
    Then the confirmation dialog says "Enable changes (read + write) for this session?"
    When I answer "y"
    Then the header shows "[RW]"
    And the write banner says "READ + WRITE ENABLED · every change asks for confirmation · :read-only (ro) to go back"
    And write mode is on

  @RW-002 @high
  Scenario Outline: Declining keeps cftui read-only
    When I type ":rw" and press enter
    And I answer "<answer>"
    Then write mode is off
    And the header shows "[RO]"

    Examples:
      | answer |
      | n      |
      | escape |

  @RW-003 @high
  Scenario: :read-only goes back to read-only
    Given write mode was enabled
    When I type ":ro" and press enter
    Then write mode is off
    And the write banner is hidden

  @RW-004 @critical
  Scenario: In read-only mode, change keys explain how to enable writes and send nothing
    Given I opened the triggers of pipeline "z_old_1/sandbox"
    And the request count is noted
    When I press "d" on the row "on-push"
    Then the flash message is "read-only: run :read-write (rw) to enable changes"
    And no request is recorded

  @RW-005 @critical
  Scenario Outline: The transport refuses writes while read-only, even if a component asks
    When any component asks the HTTP client to send "<method>" to "<path>"
    Then the HTTP client raises a read-only violation error
    And no bytes are written to the network

    Examples:
      | method | path                                  |
      | PUT    | /api/pipelines/z_old_1%2Fsandbox       |
      | PATCH  | /api/projects/65a1b2c3d4e5f60718293a4b |

  @RW-006 @critical
  Scenario Outline: Read + write mode only allows the listed writes
    Given write mode was enabled
    When any component asks the HTTP client to send "<method>" to "<path>"
    Then the request <outcome>

    Examples:
      | method | path                                                       | outcome                       |
      | PUT    | /api/pipelines/z_old_1%2Fsandbox                            | is sent                       |
      | PATCH  | /api/projects/65a1b2c3d4e5f60718293a4b                      | is refused before the network |
      | DELETE | /api/hermes/triggers/cron%3A0%200%20%2A%20%2A%20%2A/65a1b2c3d4e5f60718293a4b | is sent |
      | DELETE | /api/pipelines/z_old_1%2Fsandbox                            | is refused before the network |
      | POST   | /api/pipelines/run/z_old_1%2Fsandbox                        | is refused before the network |
      | DELETE | /api/progress/65a1b2c3d4e5f60718293a4b                      | is refused before the network |
      | GET    | /api/builds/rebuild/65a1b2c3d4e5f60718293a4b                | is refused before the network |
      | GET    | /api/pipelines/z_old_1%2Fsandbox?decryptVariables=true      | is refused before the network |
      | PUT    | /api/pipelines/z_old_1%2Fsandbox?disableRevisionCheck=true  | is refused before the network |

  @RW-007 @critical
  Scenario: Cancelling a change sends nothing
    Given write mode was enabled
    And I opened the triggers of pipeline "z_old_1/sandbox"
    And the request count is noted
    When I press "space" on the row "on-push"
    And I answer "n"
    Then no request is recorded

  @RW-008 @high
  Scenario: A failed write is reported once and not retried
    Given write mode was enabled
    And "PUT /api/pipelines/z_old_1%2Fsandbox" fails once with status 503
    And I opened the triggers of pipeline "z_old_1/sandbox"
    When I press "space" on the row "on-push"
    And I answer "y"
    Then exactly 1 PUT request was sent to "/api/pipelines/z_old_1%2Fsandbox"
    And the flash message is "change not applied: 503 Service Unavailable"

  @RW-009 @high
  Scenario: A conflict asks to reload instead of overwriting
    Given write mode was enabled
    And "PUT /api/pipelines/z_old_1%2Fsandbox" fails once with status 409
    And I opened the triggers of pipeline "z_old_1/sandbox"
    When I press "space" on the row "on-push"
    And I answer "y"
    Then the flash message is "change not applied: the pipeline changed elsewhere; press r to reload and try again"
