# language: en
Feature: Pipeline and project variables
  Variables can be listed and, in read + write mode, added, changed and deleted. Encrypted
  values are never read: they show as ***** and can only be replaced.

  Background:
    Given pipeline "z_old_1/sandbox" has the variables "A=1, B=2, SECRET=*"
    And project "z_old_1" has the variables "REGION=sa-east-1, TOKEN=*"
    And masked values are trusted to be kept by Codefresh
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

  @VAR-003 @critical
  Scenario: Adding a pipeline variable sends the full list with only the new variable added
    Given write mode was enabled
    And I opened the variables of pipeline "z_old_1/sandbox"
    When I add the variable "C" with value "3"
    Then the confirmation dialog says "PUT /api/pipelines/z_old_1%2Fsandbox"
    And the confirmation dialog says "+ C = 3"
    When I answer "y"
    Then the last PUT to "/api/pipelines/z_old_1%2Fsandbox" has the variables "A=1, B=2, SECRET=*****, C=3"
    And the flash message is "applied: + C"
    And the row "C" shows "3" in column "VALUE"

  @VAR-004 @critical
  Scenario: Changing a value shows old and new values
    Given write mode was enabled
    And I opened the variables of pipeline "z_old_1/sandbox"
    When I change the variable "A" to "10"
    Then the confirmation dialog says "~ A: 1 → 10"
    When I answer "y"
    Then the last PUT to "/api/pipelines/z_old_1%2Fsandbox" has the variables "A=10, B=2, SECRET=*****"

  @VAR-005 @critical
  Scenario: Deleting a variable
    Given write mode was enabled
    And I opened the variables of pipeline "z_old_1/sandbox"
    When I delete the variable "B"
    Then the confirmation dialog says "- B"
    When I answer "y"
    Then the last PUT to "/api/pipelines/z_old_1%2Fsandbox" has the variables "A=1, SECRET=*****"

  @VAR-006 @critical
  Scenario: A new encrypted value is sent once and never shown or logged
    Given write mode was enabled
    And I opened the variables of pipeline "z_old_1/sandbox"
    When I add the encrypted variable "API_KEY" with value "s3cr3t-v4lue"
    Then the confirmation dialog says "+ API_KEY = ***** (encrypted)"
    And the confirmation dialog does not contain "s3cr3t-v4lue"
    When I answer "y"
    Then the last PUT to "/api/pipelines/z_old_1%2Fsandbox" sends "API_KEY" encrypted with "s3cr3t-v4lue"
    And the text "s3cr3t-v4lue" does not appear on the screen
    And the text "s3cr3t-v4lue" does not appear in the debug log file

  @VAR-007 @high
  Scenario: Project variables are changed with PATCH
    Given write mode was enabled
    And I opened the variables of project "z_old_1"
    When I change the variable "REGION" to "us-east-1"
    And I answer "y"
    Then the last PATCH to "/api/projects/{z_old_1}" has the variables "REGION=us-east-1, TOKEN=*****"

  @VAR-008 @critical
  Scenario: Writes to a resource with encrypted variables wait until the masked round trip is verified
    Given masked values are not yet trusted
    And write mode was enabled
    And I opened the variables of pipeline "z_old_1/sandbox"
    And the request count is noted
    When I add the variable "C" with value "3"
    Then the flash message is "blocked: this resource has encrypted variables; run tools/probe-write.sh in a sandbox and set [write] masked_values_verified = true"
    And no request is recorded

  @VAR-009 @medium
  Scenario Outline: Invalid variable names are refused before confirmation
    Given write mode was enabled
    And I opened the variables of pipeline "z_old_1/sandbox"
    When I add the variable "<key>" with value "x"
    Then the flash message is "<message>"

    Examples:
      | key   | message                                                         |
      | A     | variable 'A' already exists: use e to change it                  |
      | 1BAD  | invalid name '1BAD': use letters, digits and _, not starting with a digit |
      | a b   | invalid name 'a b': use letters, digits and _, not starting with a digit  |
