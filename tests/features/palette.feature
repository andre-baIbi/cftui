# language: en
Feature: Codefresh color palette
  The UI uses the Codefresh palette (taken from the official docs site CSS). Table rows
  alternate with a subtle background difference, like a spreadsheet.

  Background:
    Given 6 pipelines exist in project "api"
    And the application is running
    And I typed ":pipelines"

  @PAL-001 @high
  Scenario: The Codefresh theme is active
    Then the active theme is "codefresh"
    And the theme colors are
      | role       | hex     |
      | primary    | #11B5A4 |
      | secondary  | #3D7C84 |
      | accent     | #5FFFBF |
      | background | #212437 |
      | surface    | #2B2E41 |
      | panel      | #35384B |
      | foreground | #F7F9F9 |
      | warning    | #FFE484 |
      | error      | #F57F7F |

  # Measured on the rendered lines, not on the stylesheet.
  @PAL-002 @high
  Scenario: Even and odd rows differ subtly
    When I move the cursor away from rows 2 and 3
    Then rows 2 and 3 have different backgrounds
    And the contrast ratio between the backgrounds of rows 2 and 3 is between 1.03 and 1.15
    And rows 2 and 4 have the same background

  @PAL-003 @high
  Scenario: Text stays readable on both row colors and on the cursor row
    When I move the cursor away from rows 2 and 3
    Then the text contrast on row 2 is at least 7.0
    And the text contrast on row 3 is at least 7.0
    And the text contrast on the cursor row is at least 4.5
    And the cursor row background differs from both row colors

  @PAL-004 @medium
  Scenario: The table header uses the Codefresh table header color
    Then the table header background is "#3D7C84"

  @PAL-005 @medium
  Scenario Outline: Build statuses use palette colors
    Then the status "<status>" is drawn in "<hex>"

    Examples:
      | status     | hex     |
      | SUCCESS    | #5FFFBF |
      | FAILED     | #F57F7F |
      | RUNNING    | #508EEB |
      | PENDING    | #FFE484 |
      | APPROVAL   | #646FD4 |
      | TERMINATED | #F78132 |
