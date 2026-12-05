driver
(
  name "writelog"
  log_directory "__LOGDIR__"
  basename "__BASENAME__"
  requires ["laser:0" "position2d:0"]
  provides ["log:0"]
  alwayson 1
  autorecord 1
)
