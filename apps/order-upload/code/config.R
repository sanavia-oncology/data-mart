# Read ~/.env_data_mart_order_upload (KEY=VALUE) and resolve app paths.

APP_ENV_FILE <- "~/.env_data_mart_order_upload"

read_env_file <- function(path) {
    path <- path.expand(path)
    if (!file.exists(path)) return(stats::setNames(character(0), character(0)))
    lines <- trimws(readLines(path, warn = FALSE))
    lines <- lines[nzchar(lines) & !startsWith(lines, "#")]
    lines <- sub("^export[[:space:]]+", "", lines)
    m <- regmatches(lines, regexec("^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", lines))
    keys <- vapply(m, function(x) if (length(x) == 3L) x[2] else NA_character_, character(1))
    vals <- vapply(m, function(x) if (length(x) == 3L) x[3] else NA_character_, character(1))
    ok <- !is.na(keys)
    vals <- sub('^"(.*)"$', "\\1", trimws(vals[ok]))
    vals <- sub("^'(.*)'$", "\\1", vals)
    stats::setNames(vals, keys[ok])
}

app_env_get <- function(key, default = "") {
    conf <- read_env_file(Sys.getenv("DATA_MART_ENV_FILE", APP_ENV_FILE))
    if (key %in% names(conf) && nzchar(conf[[key]])) unname(conf[[key]]) else default
}

# Atomic + 0600: readers never see half a file, and secrets stay owner-only.
write_env_file <- function(path, vals) {
    tmp <- paste0(path, ".tmp")
    writeLines(sprintf('%s="%s"', names(vals), unlist(vals)), tmp)
    Sys.chmod(tmp, "0600")
    if (!file.rename(tmp, path)) { unlink(tmp); stop("could not replace ", path) }
}

# Merge rather than overwrite: the form is the only writer today, but a stray key shouldn't vanish.
app_env_write <- function(updates) {
    path <- path.expand(Sys.getenv("DATA_MART_ENV_FILE", APP_ENV_FILE))
    merged <- as.list(read_env_file(path))
    for (k in names(updates)) {
        v <- updates[[k]]
        merged[[k]] <- trimws(as.character(if (is.null(v)) "" else v))
    }
    merged <- merged[nzchar(unlist(merged))]
    write_env_file(path, merged)
}

# What differs between order types: the scripts the app runs and the status mirror they keep.
ORDER_TYPES <- list(
    genscript = list(upload = "genscript_order_uploader.py", cleanup = "dev-tools/cleanup_run.py",
                     status = "genscript_status.py", mirror = "status-%s.json"),
    adc       = list(upload = "adc_lot_uploader.py", cleanup = "dev-tools/adc_lot_cleanup.py",
                     status = "adc_status.py", mirror = "status-adc-%s.json")
)

build_cfg <- function(app_dir) {
    conf <- read_env_file(Sys.getenv("DATA_MART_ENV_FILE", APP_ENV_FILE))
    getv <- function(key, default = "") {
        if (key %in% names(conf) && nzchar(conf[[key]])) return(unname(conf[[key]]))
        v <- Sys.getenv(key, ""); if (nzchar(v)) v else default
    }
    app_dir <- normalizePath(app_dir, mustWork = FALSE)    # server.R passes a trailing slash
    py <- getv("GENSCRIPT_PY")
    if (!nzchar(py)) py <- file.path(app_dir, "benchling-python-env", "bin", "python")
    list(
        app_dir     = app_dir,                             # .env + venv live here (python cwd)
        orders_dir  = getv("GS_ORDERS_DIR"),
        adc_orders_dir = getv("ADC_ORDERS_DIR"),               # unset = no ADC orders in the app
        type        = "genscript",
        scripts_dir = file.path(app_dir, "scripts"),
        logs_dir    = file.path(app_dir, "logs"),          # error logs + the status mirror
        py          = py,
        env         = getv("GENSCRIPT_ENV", "prod")
    )
}
