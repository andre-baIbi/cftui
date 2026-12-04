# language: en
Feature: Splash screen with the cftui logo
  When cftui starts, a splash screen shows only the cftui logo for 3 seconds, on the app
  background, in the Codefresh primary color. The data loads behind it. A key or a click
  closes it early, and that key does nothing else. The full logo is 100 x 43 cells; when
  the terminal is smaller, only the word "CFTUI" (41 x 5) is shown, and when that does not
  fit either, there is no splash. The splash is on by default; [startup] splash = false in
  the config file turns it off.

  @SPL-001 @high
  Scenario: The splash shows only the logo when cftui starts
    Given the splash screen is on
    And the terminal is 140 x 50
    When the application is running
    Then the splash screen is shown
    And the screen shows the full logo
    And the text "ctx:" does not appear on the screen

  @SPL-002 @high
  Scenario Outline: The logo that is shown depends on the terminal size
    Given the splash screen is on
    And the terminal is <width> x <height>
    When the application is running
    Then the splash shows <art>

    Examples: boundaries of the full logo (100 x 43) and of the word (41 x 5)
      | width | height | art           |
      | 100   | 43     | the full logo |
      | 99    | 43     | the word      |
      | 100   | 42     | the word      |
      | 41    | 5      | the word      |
      | 40    | 5      | nothing       |
      | 41    | 4      | nothing       |
      | 80    | 24     | the word      |

  @SPL-003 @high
  Scenario Outline: The splash lasts 3 seconds
    Given the splash screen is on
    And the terminal is 140 x 50
    And the application is running
    When <seconds> seconds of real time pass
    Then the splash screen is <state>

    Examples:
      | seconds | state  |
      | 2.5     | shown  |
      | 3.5     | hidden |

  @SPL-004 @medium
  Scenario Outline: A key closes the splash and does nothing else
    Given the splash screen is on
    And the terminal is 140 x 50
    And the application is running
    When I press "<key>"
    Then the splash screen is hidden
    And the "projects" view is shown with its breadcrumb
    And the command prompt is closed

    Examples:
      | key    |
      | colon  |
      | slash  |
      | enter  |
      | escape |

  @SPL-005 @medium
  Scenario: A click closes the splash
    Given the splash screen is on
    And the terminal is 140 x 50
    And the application is running
    When I click the splash screen
    Then the splash screen is hidden

  @SPL-006 @high
  Scenario: The data loads behind the splash
    Given project "z_old_1" exists
    And the splash screen is on
    And the terminal is 140 x 50
    When the application is running
    Then the splash screen is shown
    And a request was sent to "/api/projects"
    When I press "escape"
    Then the row "z_old_1" is in the table

  @SPL-007 @medium
  Scenario: The logo is drawn in the primary color on the background
    Given the splash screen is on
    And the terminal is 140 x 50
    When the application is running
    Then the logo is drawn in "#11B5A4" on "#000000"

  @SPL-008 @high
  Scenario Outline: The config file turns the splash on or off
    Given the config text is "<config>"
    When the startup settings are loaded
    Then the splash setting is <state>
    And the startup warnings are "<warnings>"

    Examples:
      | config                     | state | warnings                                                   |
      | [palette]                  | on    |                                                            |
      | [startup]                  | on    |                                                            |
      | [startup]\nsplash = true   | on    |                                                            |
      | [startup]\nsplash = false  | off   |                                                            |
      | [startup]\nsplash = "no"   | on    | invalid value for 'startup.splash': 'no' (use true or false) |
      | [startup]\nsplash = 0      | on    | invalid value for 'startup.splash': 0 (use true or false)  |
      | [startup]\nlogo = false    | on    | unknown startup key 'logo'                                 |
      | startup = 1                | on    | [startup] must be a table                                  |

  @SPL-009 @medium
  Scenario: Without a config file the splash is on
    Given there is no config file
    When the startup settings are loaded
    Then the splash setting is on
    And the startup warnings are ""

  @SPL-010 @medium
  Scenario: A config file that is not valid TOML keeps the splash on
    Given the config file contains
      """
      [startup
      """
    When the startup settings are loaded
    Then the splash setting is on
    And the startup warnings are ""

  @SPL-011 @medium
  Scenario: The [startup] section is not reported as unknown by the palette
    Given the config file contains
      """
      [startup]
      splash = false
      """
    When the palette is loaded
    Then there are no palette warnings
