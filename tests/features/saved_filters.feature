# language: en
Feature: Saved filters
  A "/" filter can be saved as the default of the screen it was typed in, for example the
  pipelines of one project. The next time that screen opens, the filter is already applied.
  Saved filters are stored in a local file; saving or removing one sends no request.

  Background:
    Given pipeline "api/deploy" exists
    And pipeline "api/deploy-legacy" exists
    And pipeline "api/worker" exists
    And pipeline "web/deploy-site" exists
    And pipeline "web/frontend" exists
    And the application is running
    And I opened the row "api"

  @SF-001 @high
  Scenario: A saved filter is applied the next time the project is opened
    Given I pressed "/" and typed "deploy"
    When I type ":save-filter" and press enter
    Then the flash message is "saved filter 'deploy' for pipelines(api)"
    When I press "escape"
    And I press "escape"
    And I open the row "api"
    Then the table shows the rows "deploy, deploy-legacy"
    And the title shows "</deploy> [saved]"

  @SF-002 @high
  Scenario: A saved filter survives a restart
    Given I pressed "/" and typed "deploy"
    And I typed ":save-filter"
    When the application restarts
    And I open the row "api"
    Then the table shows the rows "deploy, deploy-legacy"

  @SF-003 @high
  Scenario: A filter saved for one project does not apply to another project
    Given I pressed "/" and typed "worker"
    And I typed ":save-filter"
    When I type ":projects" and press enter
    And I open the row "web"
    Then the table shows the rows "deploy-site, frontend"

  @SF-004 @high
  Scenario: Clearing removes the saved filter, also after a restart
    Given I pressed "/" and typed "deploy"
    And I typed ":save-filter"
    When I type ":clear-filter" and press enter
    Then the flash message is "removed the saved filter for pipelines(api)"
    And the table shows the rows "deploy, deploy-legacy, worker"
    When the application restarts
    And I open the row "api"
    Then the table shows the rows "deploy, deploy-legacy, worker"

  @SF-005 @medium
  Scenario: Esc hides the saved filter for now and keeps it saved
    Given I pressed "/" and typed "deploy"
    And I typed ":save-filter"
    When I press "escape"
    Then the table shows the rows "deploy, deploy-legacy, worker"
    When I press "escape"
    And I open the row "api"
    Then the table shows the rows "deploy, deploy-legacy"

  @SF-006 @medium
  Scenario: The filter text can be given to the command
    When I type ":save-filter legacy" and press enter
    Then the table shows the rows "deploy-legacy"
    And the saved filter for "pipelines:api" is "legacy"

  @SF-007 @medium
  Scenario: Saving without an active filter does nothing
    When I type ":save-filter" and press enter
    Then the flash message is "no filter to save: type /text first, or :save-filter <text>"
    And no saved filters file exists

  @SF-008 @medium
  Scenario: Clearing without a saved filter says so
    When I type ":clear-filter" and press enter
    Then the flash message is "no saved filter for pipelines(api)"

  @SF-009 @medium
  Scenario: The filters view lists every saved filter
    Given I pressed "/" and typed "deploy"
    And I typed ":save-filter"
    And I typed ":projects"
    And I pressed "/" and typed "web"
    And I typed ":save-filter"
    When I type ":filters" and press enter
    Then the table columns are "VIEW, FILTER"
    And the row "pipelines(api)" shows "deploy" in column "FILTER"
    And the row "projects" shows "web" in column "FILTER"

  @SF-010 @medium
  Scenario Outline: Full names and aliases
    When I type ":<save> worker" and press enter
    Then the saved filter for "pipelines:api" is "worker"
    When I type ":<clear>" and press enter
    Then there is no saved filter for "pipelines:api"
    When I type ":<list>" and press enter
    Then the "filters" view is shown with its breadcrumb

    Examples:
      | save        | clear        | list    |
      | save-filter | clear-filter | filters |
      | sf          | cf           | fl      |

  @SF-011 @high
  Scenario: Saving writes only a private local file and sends no request
    Given the request count is noted
    When I type ":save-filter deploy" and press enter
    Then the saved filters file has mode 0600
    And no request is recorded

  @SF-012 @medium
  Scenario: A corrupt saved filters file is reported and replaced on the next save
    Given the saved filters file contains "{not json"
    When the application restarts
    Then the flash message contains "saved filters file is not valid JSON"
    When I open the row "api"
    And I type ":save-filter worker" and press enter
    Then the saved filter for "pipelines:api" is "worker"

  @SF-013 @medium
  Scenario: Filters can also be saved for the builds of a pipeline
    Given pipeline "api/deploy" has a build "b1" committed by "maria" and run by "andre"
    And pipeline "api/deploy" has a build "b2" committed by "joao" and run by "ci-bot"
    And I opened the row "deploy"
    And I opened the row "builds"
    When I type ":save-filter ci-bot" and press enter
    And I press "escape"
    And I press "escape"
    And I open the row "builds"
    Then the table shows 1 rows

  @SF-014 @low
  Scenario: Screens without a stable identity cannot save a filter
    Given pipeline "api/deploy" has a build "b1" committed by "maria" and run by "andre"
    And I opened the row "deploy"
    And I opened the row "builds"
    And I pressed "enter"
    When I type ":save-filter main" and press enter
    Then the flash message is "filters can be saved in the projects, pipelines and builds views"
