# language: en
Feature: Resource tables
  Tables show tags, short pipeline names and a loading screen on first load. Rows
  always render complete, also when data arrives after the view is open.

  @UI-001 @high
  Scenario: The projects view has a TAGS column
    Given project "infra" has the tags "aws, prod"
    And project "web" has no tags
    And the application is running
    When I type ":projects" and press enter
    Then the table columns are "NAME, PIPELINES, TAGS"
    And the row "infra" shows "aws, prod" in column "TAGS"
    And the row "web" shows "-" in column "TAGS"

  @UI-002 @high
  Scenario: The pipelines view has a TAGS column and names without the project
    Given pipeline "automacoes-avante-devops/codefresh-override-shutdown-build" has the tags "ops"
    And pipeline "automacoes-avante-devops/old" has no tags
    And the application is running
    When I type ":projects" and press enter
    And I open the row "automacoes-avante-devops"
    Then the title shows "pipelines(automacoes-avante-devops)"
    And the table columns are "NAME, PROJECT, TAGS, BUILDS"
    And the row "codefresh-override-shutdown-build" shows "ops" in column "TAGS"
    And the row "old" shows "-" in column "TAGS"
    And no row in column "NAME" contains "/"

  @UI-002 @high
  Scenario: The global pipelines view also shows names without the project
    Given pipeline "api/deploy" exists
    And pipeline "web/frontend" exists
    And the application is running
    When I type ":pipelines" and press enter
    Then the row "deploy" shows "api" in column "PROJECT"
    And the row "frontend" shows "web" in column "PROJECT"

  @UI-003 @high
  Scenario Outline: The "/" filter matches tags
    Given project "infra" has the tags "aws, prod"
    And project "web" has the tags "frontend"
    And pipeline "infra/terraform" has the tags "aws"
    And pipeline "web/site" has the tags "frontend"
    And the application is running
    And I typed ":<command>"
    When I press "/" and type "aws"
    Then the table shows only "<row>"

    Examples:
      | command   | row       |
      | projects  | infra     |
      | pipelines | terraform |

  @UI-004 @high
  Scenario Outline: The first load of a view shows a loading screen
    Given pipeline "api/deploy" has a finished build "b1"
    And the response to "<path>" is held
    And the application is running
    When I type ":<command>" and press enter
    Then the loading screen says "Loading <what>…"
    And the table is hidden
    When the response to "<path>" is released
    Then the loading screen is hidden
    And the table shows <rows> rows

    Examples:
      | command   | path           | what      | rows |
      | pipelines | /api/pipelines | pipelines | 1    |
      | builds    | /api/workflow  | builds    | 1    |

  @UI-004 @high
  Scenario: Opening a project before its pipelines are loaded shows a loading screen
    Given pipeline "api/deploy" exists
    And the response to "/api/pipelines" is held
    And the application is running
    When I open the row "api"
    Then the loading screen says "Loading pipelines…"
    When the response to "/api/pipelines" is released
    Then the loading screen is hidden
    And the table shows 1 rows

  @UI-004 @high
  Scenario: The steps and log views show a loading screen on first load
    Given pipeline "api/deploy" has a finished build "b1"
    And the application is running
    And I typed ":builds"
    And the response to the steps of build "b1" is held
    When I press "enter"
    Then the loading screen says "Loading steps…"
    When the response to the steps of build "b1" is released
    Then the loading screen is hidden

  @UI-004 @high
  Scenario: A later refresh keeps the data on screen
    Given pipeline "api/deploy" has a finished build "b1"
    And the application is running
    And I typed ":builds"
    And the response to "/api/workflow" is held
    When I press "r"
    Then the loading screen is hidden
    And the table shows 1 rows
    And the title shows "refreshing"
    When the response to "/api/workflow" is released
    Then the title does not show "refreshing"

  @UI-004 @high
  Scenario: A first load that fails shows the reason instead of an empty table
    Given pipeline "api/deploy" exists
    And "GET /api/workflow" fails 3 times with status 503
    And the application is running
    When I type ":builds" and press enter
    Then the loading screen says "Could not load builds: 503 Service Unavailable · press r to retry"
    And the table is hidden

  @UI-005 @critical
  Scenario: Rows render complete when a project is opened with enter (evidence 1)
    Given project "automacoes-avante-devops" has 34 pipelines with long names
    And project "other" has no tags
    And the application is running
    When I open the row "automacoes-avante-devops"
    Then every visible row shows its complete pipeline name
    When I press "escape"
    And I press "down"
    And I press "up"
    And I open the row "automacoes-avante-devops"
    Then every visible row shows its complete pipeline name

  @UI-005 @critical
  Scenario: Rows render complete when the data arrives after the view is open
    Given project "automacoes-avante-devops" has 34 pipelines with long names
    And the response to "/api/pipelines" is held
    And the application is running
    When I open the row "automacoes-avante-devops"
    And the response to "/api/pipelines" is released
    Then every visible row shows its complete pipeline name
