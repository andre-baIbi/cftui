# language: en
Feature: Read-only guarantee
  The application can never change anything in Codefresh. The HTTP transport refuses
  every request that is not in the compiled allow-list, before the network.

  @RO-001 @critical
  Scenario Outline: Only allow-listed requests are sent
    When the application attempts "<method>" "<url>"
    Then the request <outcome>
    And the API call log shows "<method> <label>" with outcome "<log>"

    Examples:
      | method | url                                                                                      | label                                              | outcome                       | log     |
      | GET    | https://g.codefresh.io/api/pipelines?projectId=p1&limit=50                               | /api/pipelines                                     | is sent                       | sent    |
      | GET    | https://g.codefresh.io/api/builds/65a1b2c3d4e5f60718293a4b                               | /api/builds/{oid}                                  | is sent                       | sent    |
      | GET    | https://g.codefresh.io/api/builds/rebuild/65a1b2c3d4e5f60718293a4b                       | /api/builds/rebuild/{oid}                          | is refused before the network | blocked |
      | GET    | https://g.codefresh.io/api/workflow/65a1b2c3d4e5f60718293a4b/pending-approval/approve    | /api/workflow/{oid}/pending-approval/approve       | is refused before the network | blocked |
      | GET    | https://g.codefresh.io/api/workflow/65a1b2c3d4e5f60718293a4b/pending-approval/deny       | /api/workflow/{oid}/pending-approval/deny          | is refused before the network | blocked |
      | GET    | https://g.codefresh.io/api/user/context                                                  | /api/user/context                                  | is refused before the network | blocked |
      | GET    | https://g.codefresh.io/api/workflow?limit=25&committer=x                                 | /api/workflow                                      | is refused before the network | blocked |
      | GET    | https://evil.example.com/api/user                                                        | evil.example.com/…                                 | is refused before the network | blocked |
      | GET    | http://g.codefresh.io/api/user                                                           | /api/user                                          | is refused before the network | blocked |
      | DELETE | https://g.codefresh.io/api/progress/65a1b2c3d4e5f60718293a4b                             | /api/progress/{oid}                                | is refused before the network | blocked |
      | POST   | https://g.codefresh.io/api/builds/65a1b2c3d4e5f60718293a4b/                              | /api/builds/{oid}/                                 | is refused before the network | blocked |

  # V2 allows editing variables, triggers and the workflow (write_mode.feature). Running,
  # restarting, terminating, approving and denying builds stay impossible in every mode.
  @RO-002 @critical
  Scenario: No key or colon command can restart, run, terminate, approve or deny
    Given pipeline "api/deploy" has a "error" build "b1"
    And the application is running
    And I typed ":builds"
    When I press every bound key in the builds view
    And I run every registered colon command
    Then no request to a mutating endpoint is recorded
    And every recorded request is a GET
    And the help view lists no restart, run, terminate, approve or deny action

  @RO-004 @critical
  Scenario Outline: The HTTP client rejects any method other than GET
    When any component asks the HTTP client to send "<method>"
    Then the HTTP client raises a read-only violation error
    And no bytes are written to the network
    And the violation is shown in the status bar

    Examples:
      | method |
      | POST   |
      | PUT    |
      | PATCH  |
      | DELETE |
      | HEAD   |

  @RO-005 @critical
  Scenario Outline: Secret-revealing parameters are refused
    When the application builds the request "GET <path>?<param>=true"
    Then the request is refused before the network
    And the API call log shows reason "secret-revealing parameter <param>"

    Examples:
      | path           | param            |
      | /api/pipelines | decryptVariables |
      | /api/projects  | decrypt          |
      | /api/workflow  | decrypt          |
