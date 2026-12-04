# language: en
Feature: Sort the variables by name or keep the original order
  In the variables view, "s" switches between the original order (as the API returns the
  list, which is the order shown in the Codefresh UI) and the order by name. The order by
  name ignores case; keys that differ only in case keep a fixed order (uppercase first).
  The choice is for the session and applies to pipeline and project variables. Sorting is
  done on the screen only: it never sends a request, also in read + write mode.

  Background:
    Given pipeline "z_old_1/sandbox" has the variables "ZETA=1, alpha=2, Beta=3, _X=4, 9LIVES=5"
    And project "z_old_1" has the variables "REGION=sa-east-1, TOKEN=*, APP=web"
    And the application is running

  @VAR-012 @high
  Scenario Outline: The variables open in the original order
    Given I opened the variables of <owner>
    Then the keys are "<keys>" in this order
    And the title does not show "[by name]"

    Examples:
      | owner                      | keys                             |
      | pipeline "z_old_1/sandbox" | ZETA, alpha, Beta, _X, 9LIVES    |
      | project "z_old_1"          | REGION, TOKEN, APP               |

  @VAR-013 @high
  Scenario Outline: "s" sorts the variables by name, case ignored
    Given I opened the variables of <owner>
    When I press "s"
    Then the keys are "<keys>" in this order
    And the title shows "[by name]"
    And the flash message is "variables: sorted by name (s: original order)"

    Examples:
      | owner                      | keys                             |
      | pipeline "z_old_1/sandbox" | 9LIVES, _X, alpha, Beta, ZETA    |
      | project "z_old_1"          | APP, REGION, TOKEN               |

  @VAR-014 @high
  Scenario Outline: "s" switches between the two orders
    Given I opened the variables of pipeline "z_old_1/sandbox"
    When I press "s" <times> times
    Then the keys are "<keys>" in this order

    Examples:
      | times | keys                          |
      | 1     | 9LIVES, _X, alpha, Beta, ZETA |
      | 2     | ZETA, alpha, Beta, _X, 9LIVES |
      | 3     | 9LIVES, _X, alpha, Beta, ZETA |
      | 4     | ZETA, alpha, Beta, _X, 9LIVES |

  @VAR-015 @medium
  Scenario Outline: Keys that differ only in case have a fixed order
    Given pipeline "z_old_1/sandbox" has the variables "<given>"
    And I opened the variables of pipeline "z_old_1/sandbox"
    When I press "s"
    Then the keys are "<sorted>" in this order

    Examples:
      | given        | sorted       |
      | a=1, A=2     | A, a         |
      | A=1, a=2     | A, a         |
      | b=1, a=2, B=3 | a, B, b     |

  @VAR-016 @high
  Scenario Outline: The cursor stays on the same variable when the order changes
    Given I opened the variables of pipeline "z_old_1/sandbox"
    And I selected the row "<row>"
    When I press "s" <times> times
    Then the cursor is on the row "<row>"

    Examples:
      | row    | times |
      | ZETA   | 1     |
      | 9LIVES | 1     |
      | Beta   | 2     |

  @VAR-017 @medium
  Scenario: The order by name applies to the filtered rows
    Given I opened the variables of pipeline "z_old_1/sandbox"
    And I pressed "/" and typed "a"
    When I press "s"
    Then the keys are "alpha, Beta, ZETA" in this order

  @VAR-018 @high
  Scenario: The order is kept after a refresh and for other variables in the session
    Given I opened the variables of pipeline "z_old_1/sandbox"
    And I pressed "s"
    When I press "r"
    Then the keys are "9LIVES, _X, alpha, Beta, ZETA" in this order
    When I open the variables of project "z_old_1"
    Then the keys are "APP, REGION, TOKEN" in this order
    And the title shows "[by name]"

  @VAR-019 @critical
  Scenario Outline: Sorting sends no request, also in read + write mode
    Given <mode>
    And I opened the variables of pipeline "z_old_1/sandbox"
    And the request count is noted
    When I press "s" 2 times
    Then no request is recorded

    Examples:
      | mode                              |
      | the application is running        |
      | write mode was enabled            |

  @VAR-020 @medium
  Scenario Outline: Sorting a list with zero or one variable
    Given pipeline "z_old_1/sandbox" has <count> variables
    And I opened the variables of pipeline "z_old_1/sandbox"
    When I press "s"
    Then the table shows <count> rows
    And the title shows "[by name]"

    Examples:
      | count |
      | 0     |
      | 1     |

  @VAR-021 @medium
  Scenario: "s" outside the variables view changes nothing
    Given I typed ":projects"
    And the request count is noted
    When I press "s"
    Then the flash message is "s sorts the variables view only"
    And the title does not show "[by name]"
    And no request is recorded
