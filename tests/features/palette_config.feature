# language: en
Feature: Custom color palette from a configuration file
  The palette can be changed in ~/.config/cftui/config.toml (or the file named by
  CFTUI_CONFIG). Keys that are missing keep the Codefresh default. A bad key or value is
  reported in the status line and ignored, and cftui still starts.

  # Rows are counted from 1: rows 1, 3, 5 are even rows (index 0, 2, 4), rows 2, 4 are odd.
  @CFG-001 @high
  Scenario Outline: A palette role in the config changes the rendered color
    Given the config file contains
      """
      [palette]
      <role> = "<hex>"
      """
    And 6 pipelines exist in project "api"
    And the application is running
    And I typed ":pipelines"
    When I move the cursor away from rows 2 and 3
    Then the <element> is drawn in "<hex>"

    Examples:
      | role       | hex     | element                 |
      | background | #101820 | background of row 3     |
      | odd_row    | #1A2430 | background of row 2     |
      | header     | #004D40 | table header background |
      | cursor     | #FFB300 | cursor row background   |
      | foreground | #E0E0E0 | text of row 2           |

  @CFG-002 @high
  Scenario: A status color in the config changes how the status is drawn
    Given the config file contains
      """
      [palette.status]
      failed = "#FF5252"
      """
    And pipeline "api/deploy" has a "error" build "b1"
    And pipeline "api/deploy" has a "success" build "b2"
    And the application is running
    And I typed ":builds"
    Then the status "FAILED" in the table is drawn in "#FF5252"
    And the status "SUCCESS" in the table is drawn in "#5FFFBF"

  @CFG-003 @high
  Scenario: Missing keys keep the Codefresh defaults
    Given the config file contains
      """
      [palette]
      cursor = "#FFB300"
      """
    When the palette is loaded
    Then the palette value "cursor" is "#FFB300"
    And every other palette value equals the Codefresh default
    And there are no palette warnings

  # Equivalence classes of invalid values.
  @CFG-004 @high
  Scenario Outline: An invalid color is reported and the default is used
    Given the config file contains
      """
      [palette]
      background = <value>
      """
    When the palette is loaded
    Then the palette value "background" is "#212437"
    And the palette warnings include "invalid color for 'background': <shown> (use #RRGGBB)"

    Examples:
      | value     | shown     |
      | "#12345"  | '#12345'  |
      | "red"     | 'red'     |
      | "#GGGGGG" | '#GGGGGG' |
      | 123       | 123       |

  @CFG-004 @medium
  Scenario: Short hex colors are accepted
    Given the config file contains
      """
      [palette]
      accent = "#0f8"
      """
    When the palette is loaded
    Then the palette value "accent" is "#00FF88"
    And there are no palette warnings

  @CFG-005 @medium
  Scenario Outline: Unknown keys are reported
    Given the config file contains
      """
      <content>
      """
    When the palette is loaded
    Then the palette warnings include "<warning>"

    Examples:
      | content                              | warning                                 |
      | [palette]\nbackgrond = "#000000"     | unknown palette key 'backgrond'         |
      | [palette.status]\nbroken = "#000000" | unknown status 'broken'                 |
      | [colors]\nbackground = "#000000"     | unknown section 'colors'                |

  @CFG-006 @high
  Scenario: A file that is not valid TOML is reported and the defaults are used
    Given the config file contains
      """
      [palette
      background = "#000000"
      """
    When the palette is loaded
    Then the palette warnings include "config file is not valid TOML"
    And every palette value equals the Codefresh default

  @CFG-007 @medium
  Scenario: No config file means the defaults and no warning
    Given there is no config file
    When the palette is loaded
    Then every palette value equals the Codefresh default
    And there are no palette warnings

  @CFG-008 @medium
  Scenario: CFTUI_CONFIG names the config file
    Given CFTUI_CONFIG points to a file that contains
      """
      [palette]
      cursor = "#FFB300"
      """
    When the palette is loaded from the default location
    Then the palette value "cursor" is "#FFB300"

  # Measured property: a custom palette can make text unreadable.
  @CFG-009 @medium
  Scenario: A palette with low text contrast is applied but reported
    Given the config file contains
      """
      [palette]
      foreground = "#2A2D40"
      """
    When the palette is loaded
    Then the palette value "foreground" is "#2A2D40"
    And the palette warnings include "low contrast: foreground on background is 1.1:1 (4.5:1 recommended)"

  @CFG-010 @high
  Scenario: The warnings are shown in the status line and cftui still starts
    Given the config file contains
      """
      [palette]
      background = "red"
      """
    And the application is running with the config file
    Then the flash message contains "invalid color for 'background'"
    And the active theme is "codefresh"

  # Golden file: the documented example must stay valid.
  @CFG-011 @medium
  Scenario: The example config in the docs loads without warnings and equals the defaults
    Given the config file is "docs/config.example.toml"
    When the palette is loaded
    Then there are no palette warnings
    And every palette value equals the Codefresh default

  @CFG-012 @medium
  Scenario: A leftover [write] section is reported as no longer used
    Given the config file contains
      """
      [write]
      masked_values_verified = true
      """
    When the palette is loaded
    Then the palette warnings include "[write] is no longer used: cftui never writes pipelines with encrypted variables (ADR 0005); remove the section"
    And every palette value equals the Codefresh default
