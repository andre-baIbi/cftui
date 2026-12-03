# language: en
Feature: Codefresh color palette
  The app background is black and the text is white. Everything else (cursor, table header,
  badges, statuses, bars) uses the Codefresh palette, taken from the official docs site CSS.
  Table rows alternate with a subtle background difference, like a spreadsheet.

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
      | background | #000000 |
      | surface    | #2B2E41 |
      | panel      | #35384B |
      | foreground | #FFFFFF |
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

  # Measured on the rendered lines (2.2.0: black background, white text).
  @PAL-006 @high
  Scenario: The screen is black and the text is white
    When I move the cursor away from rows 2 and 3
    Then row 3 of the table is drawn on "#000000" with text "#FFFFFF"
    And row 2 of the table is drawn on "#0B0D17" with text "#FFFFFF"
    And the empty area below the table is drawn on "#000000"
    And the title line is drawn on "#000000"
    And the breadcrumb bar keeps the Codefresh panel color "#35384B"

  @PAL-006 @high
  Scenario: Logs are drawn in white on black
    Given pipeline "api/pipeline-0" has a finished build "b1"
    And I typed ":builds"
    And I pressed "l"
    Then the log view is drawn on "#000000" with text "#FFFFFF"

  @PAL-007 @medium
  Scenario: The cursor row keeps the Codefresh teal with dark text
    Then the cursor row is drawn on "#11B5A4" with text "#212437"
