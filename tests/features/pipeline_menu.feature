# language: en
Feature: Pipeline section selector
  Opening a pipeline shows a selector, like the Codefresh pipeline page: builds,
  workflow (YAML), triggers, variables and settings.

  Background:
    Given pipeline "z_old_1/sandbox" has the variables "A=1, SECRET=*"
    And pipeline "z_old_1/sandbox" has a git trigger "on-push" on "acme/app"
    And pipeline "z_old_1/sandbox" has a cron trigger "0 0 * * *"
    And pipeline "z_old_1/sandbox" has a "success" build "b1"
    And the application is running
    And I opened the row "z_old_1"

  @PIPE-001 @critical
  Scenario: Enter on a pipeline opens the section selector
    When I open the row "sandbox"
    Then the "pipeline" view is shown with its breadcrumb
    And the title shows "pipeline(z_old_1/sandbox)"
    And the table shows the rows "builds, workflow, triggers, variables, settings"
    And the row "variables" shows "2 (1 encrypted)" in column "SUMMARY"
    And the row "triggers" shows "1 git, 1 cron" in column "SUMMARY"
    And the row "workflow" shows "inline" in column "SUMMARY"

  @PIPE-002 @high
  Scenario Outline: Each section opens from the selector and esc returns to it
    Given I opened the row "sandbox"
    When I open the row "<section>"
    Then the "<view>" view is shown with its breadcrumb
    When I press "escape"
    Then the "pipeline" view is shown with its breadcrumb

    Examples:
      | section   | view      |
      | builds    | builds    |
      | workflow  | workflow  |
      | triggers  | triggers  |
      | variables | variables |
      | settings  | settings  |

  @PIPE-003 @high
  Scenario Outline: Number keys jump to a section
    Given I opened the row "sandbox"
    When I press "<key>"
    Then the "<view>" view is shown with its breadcrumb

    Examples:
      | key | view      |
      | 1   | builds    |
      | 2   | workflow  |
      | 3   | triggers  |
      | 4   | variables |
      | 5   | settings  |

  @PIPE-004 @medium
  Scenario: The settings section shows the pipeline configuration
    Given I opened the row "sandbox"
    When I open the row "settings"
    Then the row "name" shows "z_old_1/sandbox" in column "VALUE"
    And the row "project" shows "z_old_1" in column "VALUE"
    And the row "workflow source" shows "inline" in column "VALUE"
    And the row "concurrency" shows "unlimited" in column "VALUE"

  @PIPE-005 @medium
  Scenario Outline: Section commands work from the selector
    Given I opened the row "sandbox"
    When I type ":<command>" and press enter
    Then the "<view>" view is shown with its breadcrumb

    Examples:
      | command   | view      |
      | workflow  | workflow  |
      | wf        | workflow  |
      | triggers  | triggers  |
      | tr        | triggers  |
      | variables | variables |
      | var       | variables |
      | settings  | settings  |
      | set       | settings  |
