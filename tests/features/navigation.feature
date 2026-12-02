# language: en
Feature: k9s-style navigation
  Every colon command has a full name (lowercase, hyphenated) and an alias.

  Background:
    Given pipeline "api/deploy" has a finished build "b1"
    And the application is running
    And I typed ":builds"

  @NAV-001 @high
  Scenario Outline: Full name and alias open the same view
    When I type ":<command>" and press enter
    Then the "<view>" view is shown with its breadcrumb

    Examples:
      | command   | view      |
      | projects  | projects  |
      | pj        | projects  |
      | pipelines | pipelines |
      | pp        | pipelines |
      | builds    | builds    |
      | b         | builds    |
      | steps     | steps     |
      | st        | steps     |
      | logs      | logs      |
      | l         | logs      |
      | api-calls | api-calls |
      | ac        | api-calls |
      | who-am-i  | who-am-i  |
      | me        | who-am-i  |
      | help      | help      |
      | h         | help      |

  @NAV-001 @high
  Scenario Outline: The status argument maps to the API value
    When I type ":<command> failed" and press enter
    Then the last request to "/api/workflow" has "status=error"

    Examples:
      | command |
      | builds  |
      | b       |

  @NAV-003 @medium
  Scenario: An unknown command suggests the closest full name and does nothing
    Given the request count is noted
    When I type ":rebuild" and press enter
    Then the flash message is "unknown command 'rebuild' — did you mean 'builds'?"
    And no request is recorded

  @NAV-002 @medium
  Scenario: Drill-down keeps a breadcrumb and esc goes back
    When I type ":projects" and press enter
    And I press "enter"
    And I press "enter"
    And I press "enter"
    And I press "enter"
    Then the "steps" view is shown with its breadcrumb
    And the breadcrumb is "<projects> <api> <deploy> <builds> <b1sha>"
    When I press "escape"
    Then the "builds" view is shown with its breadcrumb
    When I press "escape"
    Then the "pipeline" view is shown with its breadcrumb

  @NAV-004 @medium
  Scenario: The command registry is consistent
    Then every full name matches "^[a-z]+(-[a-z]+)*$"
    And every alias matches "^[a-z]+$"
    And no alias equals any full name
    And no two commands share a name or an alias
    And the help view lists every command as "name (alias)"
