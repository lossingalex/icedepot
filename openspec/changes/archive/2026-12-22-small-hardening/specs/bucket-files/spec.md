## ADDED Requirements

### Requirement: A lost lock stops the run
An archive run SHALL check whether its lock was taken over by another run before each file, before each chunk and while waiting for free space. When it was, the run SHALL stop after the file under way, keep what is verified with its manifest, and say why it stopped and to archive the folder again later. The command SHALL exit with a non-zero status.

#### Scenario: Lock taken over while waiting for space
- **WHEN** a chunked run waits for free space and another computer takes over its lock
- **THEN** the run stops, uploads nothing more and says another run took over the lock
