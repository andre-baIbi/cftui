# language: en
Feature: Write probe in the sandbox project
  tools/probe-write.sh checks, on one pipeline of the project z_old_1, whether Codefresh
  keeps an encrypted value that is resent as "*****". It runs against a stand-in for curl
  that plays the Codefresh API.

  Background:
    Given the sandbox project "z_old_1" has the pipelines
      | name               | variables          |
      | z_old_1/with-secret | TOKEN=*           |
      | z_old_1/plain       | A=1               |

  @PRB-001 @high
  Scenario: Without --pipeline it picks a pipeline of z_old_1 without encrypted variables
    Given Codefresh keeps resent masked values
    When I run the write probe and type "z_old_1"
    Then the probe output contains "Pipeline: z_old_1/plain"
    And every write went to "z_old_1/plain"

  @PRB-002 @critical
  Scenario: Codefresh keeps the secret
    Given Codefresh keeps resent masked values
    When I run the write probe and type "z_old_1"
    Then the probe output contains "4/4 secret after the masked resend:     KEPT"
    And the probe output contains "masked_values_verified = true"
    And the pipeline "z_old_1/plain" has the variables "A=1" again

  @PRB-003 @critical
  Scenario: Codefresh replaces the secret with "*****"
    Given Codefresh saves resent masked values as they are
    When I run the write probe and type "z_old_1"
    Then the probe output contains "LOST"
    And the probe output contains "NOT OK"
    And the probe output does not contain "masked_values_verified = true"

  @PRB-004 @critical
  Scenario: A pipeline outside z_old_1 is refused before any request
    When I run the write probe with "--pipeline prod/deploy" and type "z_old_1"
    Then the probe exits with code 2
    And the probe output contains "refused: only pipelines of the sandbox project z_old_1"
    And no request was made by the probe

  @PRB-005 @high
  Scenario: Not confirming aborts before any write
    Given Codefresh keeps resent masked values
    When I run the write probe and type "no"
    Then the probe output contains "aborted"
    And the probe made no write

  @PRB-006 @medium
  Scenario: A chosen pipeline with encrypted variables shows a warning first
    Given Codefresh keeps resent masked values
    When I run the write probe with "--pipeline z_old_1/with-secret" and type "z_old_1"
    Then the probe output contains "WARNING: this pipeline has 1 encrypted variable(s)"

  @PRB-007 @critical
  Scenario: The API key never appears in the curl command line
    Given Codefresh keeps resent masked values
    When I run the write probe and type "z_old_1"
    Then no curl command line contains "SECRETVALUE"
    And every curl command line reads the header from a file
