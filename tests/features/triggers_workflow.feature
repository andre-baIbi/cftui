# language: en
Feature: Triggers and workflow YAML
  The triggers view lists git triggers (from the pipeline spec) and event triggers such as
  cron (from the triggers API). The workflow view shows the pipeline as YAML and where its
  steps come from. In read + write mode, triggers can be disabled, enabled and deleted, and
  an inline workflow can be edited in $EDITOR.

  Background:
    Given pipeline "z_old_1/sandbox" has a git trigger "on-push" on "acme/app"
    And pipeline "z_old_1/sandbox" has a cron trigger "0 0 * * *"
    And pipeline "z_old_1/sandbox" has the variables "A=1"
    And pipeline "z_old_1/referenced" uses the YAML "codefresh.yml" from "acme/app" at "main"
    And the application is running

  @TRG-001 @high
  Scenario: Git and event triggers are listed together
    When I open the triggers of pipeline "z_old_1/sandbox"
    Then the table columns are "NAME, TYPE, SOURCE, EVENTS, BRANCH, STATUS"
    And the row "on-push" shows "git" in column "TYPE"
    And the row "on-push" shows "acme/app" in column "SOURCE"
    And the row "on-push" shows "enabled" in column "STATUS"
    And the row "cron" shows "0 0 * * *" in column "SOURCE"

  @TRG-002 @high
  Scenario: A git trigger is disabled through the pipeline spec
    Given write mode was enabled
    And I opened the triggers of pipeline "z_old_1/sandbox"
    When I press "space" on the row "on-push"
    Then the confirmation dialog says "~ trigger on-push: enabled → disabled"
    When I answer "y"
    Then the last PUT to "/api/pipelines/z_old_1%2Fsandbox" has the trigger "on-push" disabled
    And the row "on-push" shows "disabled" in column "STATUS"

  @TRG-003 @high
  Scenario: A git trigger is deleted through the pipeline spec
    Given write mode was enabled
    And I opened the triggers of pipeline "z_old_1/sandbox"
    When I press "d" on the row "on-push"
    And I answer "y"
    Then the last PUT to "/api/pipelines/z_old_1%2Fsandbox" has no trigger "on-push"

  @TRG-004 @high
  Scenario: An event trigger is deleted through the triggers API
    Given write mode was enabled
    And I opened the triggers of pipeline "z_old_1/sandbox"
    When I press "d" on the row "cron"
    Then the confirmation dialog says "DELETE /api/hermes/triggers/{event}/{oid}"
    When I answer "y"
    Then a DELETE request was sent for the cron trigger of "z_old_1/sandbox"

  @TRG-005 @medium
  Scenario: Event triggers cannot be disabled, only deleted
    Given write mode was enabled
    And I opened the triggers of pipeline "z_old_1/sandbox"
    When I press "space" on the row "cron"
    Then the flash message is "event triggers can only be deleted (d)"

  @YAML-001 @high
  Scenario: The workflow of an inline pipeline is shown as YAML
    When I open the workflow of pipeline "z_old_1/sandbox"
    Then the log view shows "# source: inline (steps are stored in Codefresh)"
    And the log view shows "  name: z_old_1/sandbox"
    And the log view shows "  steps:"

  @YAML-002 @high
  Scenario: The workflow of a referenced pipeline shows its reference
    When I open the workflow of pipeline "z_old_1/referenced"
    Then the log view shows "# source: git acme/app codefresh.yml @ main (context github)"
    And the log view shows "# the steps live in that file; edit them in git"

  @YAML-003 @critical
  Scenario: Editing an inline workflow shows a diff and sends the edited pipeline
    Given write mode was enabled
    And the editor will replace "image: alpine" with "image: alpine:3.20"
    And I opened the workflow of pipeline "z_old_1/sandbox"
    When I press "e"
    Then the confirmation dialog says "-      image: alpine"
    And the confirmation dialog says "+      image: alpine:3.20"
    When I answer "y"
    Then the last PUT to "/api/pipelines/z_old_1%2Fsandbox" has the step "hello" with image "alpine:3.20"

  @YAML-004 @high
  Scenario Outline: Edits that cannot be sent are refused before confirmation
    Given write mode was enabled
    And the editor will <edit>
    And I opened the workflow of pipeline "z_old_1/sandbox"
    And the request count is noted
    When I press "e"
    Then the flash message is "<message>"
    And no request is recorded

    Examples:
      | edit                                         | message                                            |
      | not change the file                          | no changes                                         |
      | write "steps: [unclosed"                     | invalid YAML: the file was not sent                |
      | replace "name: z_old_1/sandbox" with "name: z_old_1/other" | renaming a pipeline is not supported here |

  @YAML-005 @high
  Scenario: A referenced workflow cannot be edited here
    Given write mode was enabled
    And I opened the workflow of pipeline "z_old_1/referenced"
    When I press "e"
    Then the flash message is "the steps live in git (acme/app codefresh.yml); edit them there"

  @YAML-006 @high
  Scenario: The temporary file for editing is private and removed afterwards
    Given write mode was enabled
    And the editor will replace "image: alpine" with "image: alpine:3.20"
    And I opened the workflow of pipeline "z_old_1/sandbox"
    When I press "e"
    Then the editor received a file with mode 0600
    And the edited file no longer exists

  # The probe (2026-12-02) showed that Codefresh saves a resent "*****" as the new value.
  # A PUT resends the variables, so a pipeline with encrypted variables is never written.
  @TRG-006 @YAML-007 @critical
  Scenario Outline: Pipelines with encrypted variables are never written
    Given pipeline "z_old_1/with-secret" has the variables "A=1, TOKEN=*"
    And pipeline "z_old_1/with-secret" has a git trigger "nightly" on "acme/app"
    And write mode was enabled
    And I opened the <section> of pipeline "z_old_1/with-secret"
    And the request count is noted
    When I press "<key>"
    Then the flash message is "blocked: z_old_1/with-secret has encrypted variables, and a change would overwrite them with *****"
    And no request is recorded

    Examples:
      | section  | key   |
      | triggers | space |
      | triggers | d     |
      | workflow | e     |
