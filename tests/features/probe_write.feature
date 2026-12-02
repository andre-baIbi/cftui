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
    And the probe output contains "Codefresh now keeps resent secrets"
    And the pipeline "z_old_1/plain" has the variables "A=1" again

  @PRB-003 @critical
  Scenario: Codefresh replaces the secret with "*****"
    Given Codefresh saves resent masked values as they are
    When I run the write probe and type "z_old_1"
    Then the probe output contains "LOST"
    And the probe output contains "NOT OK"
    And the probe output does not contain "Codefresh now keeps resent secrets"
    And the pipeline "z_old_1/plain" has the variables "A=1" again

  # Regression (first real run, 2026-12-02): the removal reused a copy from before the
  # masked resend, Codefresh refused it (the revision had changed) and the probe variable
  # stayed in the pipeline.
  @PRB-008 @critical
  Scenario: The probe variable is removed from a fresh copy of the pipeline
    Given Codefresh keeps resent masked values
    When I run the write probe and type "z_old_1"
    Then the probe output contains "remove probe variable:             PUT 200"
    And the pipeline "z_old_1/plain" has the variables "A=1" again

  @PRB-009 @high
  Scenario: --cleanup removes a leftover probe variable
    Given the pipeline "z_old_1/plain" still has the probe variable
    When I run the write probe with "--cleanup"
    Then the probe output contains "remove CFTUI_PROBE_SECRET from z_old_1/plain: PUT 200"
    And the pipeline "z_old_1/plain" has the variables "A=1" again

  @PRB-009 @medium
  Scenario: --cleanup with nothing to remove
    When I run the write probe with "--cleanup"
    Then the probe output contains "nothing to clean: no pipeline has CFTUI_PROBE_SECRET"
    And the probe made no write

  @PRB-010 @medium
  Scenario: A refused write shows the reason from the API
    Given Codefresh refuses every write with "pipeline is locked"
    When I run the write probe and type "z_old_1"
    Then the probe output contains "1/4 add encrypted probe variable:      PUT 400 pipeline is locked"
    And the probe output contains "stopped: the first write failed; nothing was changed"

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
