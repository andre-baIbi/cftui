# language: en
Feature: API key protection
  The key comes from a token file only. It never appears on screen, in logs, in
  crash reports or in requests to hosts other than the Codefresh API.

  Background:
    Given the API key "65a1b2c3d4e5f60718293a4b.SECRETVALUE" is configured

  @KEY-001 @critical
  Scenario: The key does not appear anywhere the user or a log can see
    Given pipeline "api/deploy" has a finished build "b1"
    And the application is running
    When I open every view including help, who-am-i and api-calls
    And a component writes request headers to the debug log
    And "GET /api/workflow" fails with status 500
    Then the text "SECRETVALUE" does not appear on any rendered screen
    And the text "SECRETVALUE" does not appear in the debug log file
    And the text "SECRETVALUE" does not appear in the error message

  @KEY-002 @critical
  Scenario Outline: The key cannot be passed on the command line
    When I start the application with the arguments "<args>"
    Then the application exits with a non-zero code
    And the message says the key must come from the token file
    And the text "SECRETVALUE" does not appear in the output
    And no request is recorded

    Examples:
      | args                                                    |
      | --api-key 65a1b2c3d4e5f60718293a4b.SECRETVALUE          |
      | 65a1b2c3d4e5f60718293a4b.SECRETVALUE                    |
      | --token=65a1b2c3d4e5f60718293a4b.SECRETVALUE            |

  @KEY-004 @critical
  Scenario: Crash output redacts secrets
    Given the HTTP double raises an unexpected exception during "GET /api/workflow"
    When the client lists builds
    And the application writes its crash report
    Then the crash report contains "Authorization: [REDACTED]"
    And the crash report does not contain "SECRETVALUE"

  @KEY-005 @critical
  Scenario: Signed log URLs are redacted
    Given pipeline "api/deploy" has a finished build "b2"
    And its signed log URL has the query "X-Goog-Expires=600&X-Goog-Signature=SIG123"
    When the client loads the full log of build "b2"
    And a component writes the signed log URL to the debug log
    Then the text "SIG123" does not appear in the debug log file
    And the API call log shows "GET storage.example.com/…" without its query string

  @KEY-009 @critical
  Scenario: The Authorization header is only sent to the Codefresh API host
    Given pipeline "api/deploy" has a finished build "b1"
    When the client loads the full log of build "b1"
    Then every request to "g.codefresh.io" carried the API key
    And the request to "storage.example.com" has no "Authorization" header

  @KEY-010 @critical
  Scenario Outline: The token file is loaded safely
    Given the token file contains <content> with mode "<mode>" on filesystem "<fs>"
    When the token file is loaded
    Then loading <result>

    Examples:
      | content                  | mode | fs    | result                                                 |
      | the key followed by CRLF | 0600 | ext4  | succeeds and the key has no trailing whitespace         |
      | a UTF-8 BOM and the key  | 0600 | ext4  | succeeds and the key has no BOM                         |
      | an empty string          | 0600 | ext4  | fails with "token file is empty"                        |
      | the key                  | 0644 | ext4  | fails with "token file must be mode 0600"               |
      | two keys on two lines    | 0600 | ext4  | fails with "exactly one key"                            |
      | the key                  | 0777 | drvfs | succeeds with a warning "Move it into WSL"              |

  @KEY-011 @high
  Scenario: A missing token file is reported with how to create it
    Given the token file path points to a file that does not exist
    When I start the application without arguments
    Then the application exits with code 2
    And the message says "token file not found"
    And the message says "mode 0600"

  @KEY-011 @high
  Scenario: The token file location comes from CFTUI_TOKEN_FILE
    Given CFTUI_TOKEN_FILE points to a valid token file
    When I start the application without arguments
    Then the application starts with the key ID "65a1b2c3d4e5f60718293a4b"
    And the debug log file exists with mode 0600
    And the text "SECRETVALUE" does not appear in the output
