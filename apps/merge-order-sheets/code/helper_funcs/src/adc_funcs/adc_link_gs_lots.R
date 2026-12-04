adc_gs_lots = function(order_files_paths, orders) {
    hold = list()

    for (oid in orders) {
        fls = order_files_paths[[oid]]
        mosp = fls[grep("merged-sheets.csv$", fls)]

        if (length(mosp)) {
            mosp_date = sub(".*([0-9]{4}-[0-9]{2}-[0-9]{2})-merged-sheets.csv$", "\\1", mosp)

            dat = read.csv(mosp[rev(order(mosp_date))[1]],
                           header = TRUE,
                           check.names = FALSE,
                           stringsAsFactors = FALSE,
                           colClasses = "character")

            hold[[oid]] = data.frame("GenScript Order" = oid,
                                     "Name" = trimws(dat[["Name"]]),
                                     "Lot No" = trimws(dat[["Lot No"]]),
                                     "assembly_id_alias" = trimws(dat[["assembly_id_alias"]]),
                                     check.names = FALSE,
                                     stringsAsFactors = FALSE)
        }
    }

    gs = do.call(rbind, hold)
    rownames(gs) = NULL
    return(gs)
}

adc_link_gs_lots = function(df, gs) {
    has_lot = "GenScript Lot No" %in% colnames(df)

    df[["GenScript Order"]] = NA
    df[["source_gs_lot_no"]] = NA
    df[["assembly_id_alias"]] = NA
    df[["n_match"]] = 0

    for (i in seq_len(nrow(df))) {
        lot = NA
        if (has_lot) {
            lot = df[i,"GenScript Lot No"]
        }

        if (!is.na(lot) && nzchar(lot)) {
            hit = which(gs[["Lot No"]] == lot)
        }else{
            hit = which(gs[["Name"]] == df[i,"Antibody"])
        }

        df[i,"n_match"] = length(hit)

        if (length(hit) == 1) {
            df[i,"GenScript Order"] = gs[hit,"GenScript Order"]
            df[i,"source_gs_lot_no"] = gs[hit,"Lot No"]
            df[i,"assembly_id_alias"] = gs[hit,"assembly_id_alias"]
        }
    }

    return(df)
}
