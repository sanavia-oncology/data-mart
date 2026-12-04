# Run the benchling python tools. wd = app_dir so their load_dotenv() finds .env;
# scripts passed by absolute path from scripts_dir (app_dir/scripts).

`%||%` <- function(a, b) if (is.null(a) || length(a) == 0L || (length(a) == 1L && is.na(a))) b else a

.script <- function(cfg, name) file.path(cfg$scripts_dir, name)

# Pin the status mirror's dir explicitly rather than leaning on the tools' <cwd>/logs default.
.penv <- function(cfg) c("current", GENSCRIPT_LOGS_DIR = cfg$logs_dir)

.spec <- function(cfg) ORDER_TYPES[[cfg$type %||% "genscript"]]

# Status script args for these ids (marker-based; no CSV needed). `sources` (ADC only) are the
# GenScript orders to re-check alongside, so the upload gate reads a fresh answer.
.status_args <- function(ids, cfg, sources = character(0))
    c(.script(cfg, .spec(cfg)$status), as.vector(rbind("--order-id", ids)),
      if (length(sources)) as.vector(rbind("--source-order-id", sources)), "--env", cfg$env)

# Synchronous: one call -> named list {state, uploaded}; list() on failure. Only the fallback for
# when a finished run left nothing in the mirror (see status_cache.R).
py_status <- function(ids, cfg) {
    if (!length(ids)) return(list())
    res <- tryCatch(processx::run(cfg$py, .status_args(ids, cfg), wd = cfg$app_dir,
                                  env = .penv(cfg), error_on_status = FALSE, timeout = 120),
                    error = function(e) { message("[py_status] ", conditionMessage(e)); NULL })
    if (is.null(res) || res$status != 0L) {
        if (!is.null(res)) message("[py_status] exit ", res$status, ": ", res$stderr)
        return(list())
    }
    tryCatch(jsonlite::fromJSON(res$stdout, simplifyVector = FALSE), error = function(e) list())
}

# Background spawn, JSON to a scratch file under logs/ — keeps Benchling round-trips off the UI
# thread. Not tempdir(): macOS purges idle /var/folders entries, and a session that outlives its
# tempdir would fail every launch. Caller polls proc$is_alive() and parses outfile once it exits.
.py_async <- function(args, cfg) {
    dir.create(cfg$logs_dir, showWarnings = FALSE, recursive = TRUE)
    outfile <- tempfile("py-", tmpdir = cfg$logs_dir, fileext = ".json")
    list(proc = processx::process$new(cfg$py, args, wd = cfg$app_dir, env = .penv(cfg),
                                      stdout = outfile, stderr = "|"),
         outfile = outfile)
}

py_status_async    <- function(ids, cfg, sources = character(0))
    .py_async(.status_args(ids, cfg, sources), cfg)

# The connection pill. write = TRUE also proves the key can push, not just read.
py_ping_async <- function(cfg, write = TRUE)
    .py_async(c(.script(cfg, "genscript_ping.py"), "--env", cfg$env,
                if (isTRUE(write)) "--write" else NULL), cfg)

py_ping_collect <- function(pp) {
    res <- tryCatch({
        txt <- paste(readLines(pp$outfile, warn = FALSE), collapse = "")
        if (nzchar(txt)) jsonlite::fromJSON(txt, simplifyVector = TRUE) else NULL
    }, error = function(e) NULL)
    tryCatch(unlink(pp$outfile), error = function(e) NULL)
    if (is.null(res) || is.null(res$ok)) return(list(ok = FALSE, reason = "check did not run"))
    list(ok = isTRUE(res$ok), reason = res$reason %||% "")
}
py_locations_async <- function(cfg) .py_async(c(.script(cfg, "genscript_locations.py"), "--env", cfg$env), cfg)

py_locations_collect <- function(lp) {
    empty <- data.frame(id = character(), name = character(), stringsAsFactors = FALSE)
    locs <- tryCatch({
        txt <- paste(readLines(lp$outfile, warn = FALSE), collapse = "")
        if (nzchar(txt)) jsonlite::fromJSON(txt, simplifyDataFrame = TRUE) else NULL
    }, error = function(e) NULL)
    tryCatch(unlink(lp$outfile), error = function(e) NULL)
    if (is.null(locs) || !NROW(locs)) return(empty)
    data.frame(id = as.character(locs$id), name = as.character(locs$name), stringsAsFactors = FALSE)
}

# Long-running upload/cleanup. `-u` = unbuffered, so python's print() streams live over the
# pipe (the uploader's log() doesn't flush); stderr folded into stdout to keep order.
py_run_async <- function(kind, order, cfg, location = NULL) {
    spec <- switch(kind,
        upload  = c(.script(cfg, .spec(cfg)$upload), "--csv", order$csv_path,
                    "--location", location, "--env", cfg$env),
        cleanup = c(.script(cfg, .spec(cfg)$cleanup), "--order-id", order$order_id,
                    "--env", cfg$env, "--yes"),
        stop("unknown kind: ", kind))
    processx::process$new(cfg$py, c("-u", spec), wd = cfg$app_dir, env = .penv(cfg),
                          stdout = "|", stderr = "2>&1")
}
