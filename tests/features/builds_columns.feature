# language: en
Feature: Build list columns
  The builds view shows who committed, who ran the build and when, both as an age and as a
  date that reads relative to today.

  @BLD-001 @high
  Scenario: The builds view has committer, executor and date columns
    Given pipeline "api/deploy" has a build "b1" committed by "maria" and run by "andre"
    And the application is running
    When I type ":builds" and press enter
    Then the table columns are "STATUS, PIPELINE, BRANCH, SHA, COMMITTER, EXECUTOR, DATE, AGE, QUEUE, RUN, TRIGGER"
    And the build row "b1" shows "maria" in column "COMMITTER"
    And the build row "b1" shows "andre" in column "EXECUTOR"

  # Decision table: the API has no response schema, so each column reads the first field
  # that is present, in this order.
  @BLD-002 @high
  Scenario Outline: Committer and executor are read from the first field present
    Given a build response with the fields <fields>
    When the build is parsed
    Then its committer is "<committer>"
    And its executor is "<executor>"

    Examples:
      | fields                                                   | committer | executor |
      | commitAuthor=maria, userName=andre                       | maria     | andre    |
      | committer=maria, initiator=andre                         | maria     | andre    |
      | commitAuthor=maria, committer=other, userName=andre      | maria     | andre    |
      | commitAuthorName=maria, triggeredBy=andre                | maria     | andre    |
      | (none)                                                   | -         | -        |
      | commitAuthor=, userName=                                 | -         | -        |

  # Boundary values around midnight, the 7-day window and the year change.
  # "now" is 2026-12-02 (a Wednesday) 10:00 in São Paulo (-03:00).
  @BLD-003 @high
  Scenario Outline: The date reads relative to today
    Given the clock is "2026-12-02T10:00:00-03:00"
    When a build created at "<created>" is shown
    Then its date is "<date>"

    Examples:
      | created                    | date             |
      | 2026-12-02T09:59:00-03:00  | today 09:59      |
      | 2026-12-02T00:00:00-03:00  | today 00:00      |
      | 2026-12-01T23:59:00-03:00  | yesterday 23:59  |
      | 2026-12-01T00:00:00-03:00  | yesterday 00:00  |
      | 2026-11-30T18:30:00-03:00  | Mon 18:30        |
      | 2026-11-26T08:00:00-03:00  | Thu 08:00        |
      | 2026-11-25T23:59:00-03:00  | Nov 25 23:59     |
      | 2026-01-01T00:00:00-03:00  | Jan 01 00:00     |
      | 2025-12-31T23:59:00-03:00  | 2025-12-31 23:59 |
      | 2026-12-02T12:59:00Z       | today 09:59      |

  @BLD-003 @medium
  Scenario: A build without a creation time shows a dash
    When a build without a creation time is shown
    Then its date is "-"

  @BLD-004 @high
  Scenario Outline: The "/" filter finds builds by date, committer or executor
    Given the clock is "2026-12-02T10:00:00-03:00"
    And pipeline "api/deploy" has a build "b1" created at "2026-12-02T09:00:00-03:00" by "maria" and "andre"
    And pipeline "api/deploy" has a build "b2" created at "2026-11-20T09:00:00-03:00" by "joao" and "ci-bot"
    And the application is running
    And I typed ":builds"
    When I press "/" and type "<query>"
    Then the table shows only the build "<build>"

    Examples:
      | query      | build |
      | today      | b1    |
      | 2026-11-20 | b2    |
      | Nov 20     | b2    |
      | maria      | b1    |
      | ci-bot     | b2    |

  @BLD-005 @high
  Scenario: Long names are shortened so that DATE and AGE stay visible in 140 columns
    Given pipeline "automacoes-avante-devops/codefresh-override-shutdown-build-with-a-very-long-name" has a build "b1" committed by "maria.souza.da.silva.santos@ipiranga.ipiranga" and run by "andre.balbi.ext@ipiranga.ipiranga"
    And the application is running
    When I type ":builds" and press enter
    Then the rendered header line shows "DATE" and "AGE"
    And the build row "b1" shows a PIPELINE value that ends with "…"
    And the build row "b1" shows "today" in the rendered line
