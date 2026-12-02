# language: en
Feature: Pipeline and project variables (view only)
  Variables can be listed. They cannot be changed from cftui: the API has no way to change
  one variable, a change resends the whole list, and Codefresh then saves the masked
  secrets as "*****" (tools/probe-write.sh, z_old_1, 2026-12-02: LOST). See ADR 0005.

  Background:
    Given pipeline "z_old_1/sandbox" has the variables "A=1, B=2, SECRET=*"
    And project "z_old_1" has the variables "REGION=sa-east-1, TOKEN=*"
    And the application is running

  @VAR-001 @high
  Scenario: The variables of a pipeline are listed with encrypted values masked
    When I open the variables of pipeline "z_old_1/sandbox"
    Then the table columns are "KEY, VALUE, ENCRYPTED"
    And the row "A" shows "1" in column "VALUE"
    And the row "SECRET" shows "*****" in column "VALUE"
    And the row "SECRET" shows "yes" in column "ENCRYPTED"
    And no request had the parameter "decryptVariables"

  @VAR-002 @high
  Scenario: The variables of a project open with v on the project row
    Given I typed ":projects"
    When I press "v" on the row "z_old_1"
    Then the "variables" view is shown with its breadcrumb
    And the title shows "variables(project z_old_1)"
    And the row "REGION" shows "sa-east-1" in column "VALUE"
    And the row "TOKEN" shows "*****" in column "VALUE"

  # Removed in 2.1.0: adding, changing and deleting variables (was VAR-003 … VAR-009).
  @VAR-010 @critical
  Scenario Outline: Variables stay read-only in read + write mode
    Given write mode was enabled
    And I opened the variables of <owner>
    And the request count is noted
    When I press "<key>"
    Then the flash message is "variables are read-only in cftui: change them in the Codefresh UI"
    And no request is recorded

    Examples:
      | owner                       | key |
      | pipeline "z_old_1/sandbox"  | a   |
      | pipeline "z_old_1/sandbox"  | e   |
      | pipeline "z_old_1/sandbox"  | d   |
      | project "z_old_1"           | a   |
      | project "z_old_1"           | e   |
      | project "z_old_1"           | d   |

  @VAR-011 @critical
  Scenario: Project variables cannot be sent even if a component asks
    Given write mode was enabled
    When any component asks the HTTP client to send "PATCH" to "/api/projects/65a1b2c3d4e5f60718293a4b"
    Then the request is refused before the network
