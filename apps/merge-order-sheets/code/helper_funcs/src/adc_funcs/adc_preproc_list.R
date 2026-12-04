adc_list_columns = c("ADC #" = "ADC #",
                     "ADC ID" = "ADC ID",
                     "Ab" = "Antibody",
                     "Payload" = "payload",
                     "Lot No" = "Lot No",
                     "Amount (mg)" = "Amount(mg)",
                     "DAR" = "DAR",
                     "Purity (%)" = "Purity(%)",
                     "FDRI (%)" = "FDRI(%)",
                     "Endotoxin (EU/mg)" = "Endotoxin(EU/mg)",
                     "Conc. (mg/mL)" = "Concentration(mg/ml)",
                     "Formulation Buffer" = "Buffer",
                     "Unit(Tube)" = "Unit(Tube)")

adc_list_optional = c("Size-Volume(ml)", "GenScript Lot No")

adc_preproc_list = function(path) {
    df = readxl::read_excel(path, sheet=1, col_types="text")
    df = as.data.frame(df, check.names=FALSE, stringsAsFactors=FALSE)

    nms = trimws(gsub("\\s+", " ", colnames(df)))
    colnames(df) = gsub("^\\*", "", nms)

    if ("Lot No" %in% colnames(df)) {
        df = df[!is.na(df[["Lot No"]]),,drop=FALSE]
    }

    for (j in colnames(df)) {
        df[[j]] = trimws(df[[j]])
    }

    if ("Formulation Buffer" %in% colnames(df)) {
        x = df[["Formulation Buffer"]]
        for (i in seq_along(x)) {
            if (is.na(x[i]) & i > 1) {
                x[i] = x[i-1]
            }
        }
        df[["Formulation Buffer"]] = x
    }

    num = c("ADC #", "Amount (mg)", "DAR", "Purity (%)", "FDRI (%)",
            "Endotoxin (EU/mg)", "Conc. (mg/mL)", "Unit(Tube)", "Size-Volume(ml)")
    for (j in num[num %in% colnames(df)]) {
        x = df[[j]]
        sel = grepl("^-?[0-9]*\\.?[0-9]+$", x)
        x[sel] = as.character(signif(as.numeric(x[sel]), 12))
        df[[j]] = x
    }

    rownames(df) = NULL
    return(df)
}

adc_list_check = function(df) {
    missing_cols = names(adc_list_columns)[!names(adc_list_columns) %in% colnames(df)]

    if (length(missing_cols)) {
        check = paste0("ADC list is missing column(s): ",
                       paste0(missing_cols, collapse=", "))
    }else{
        order_id = unique(sub("-.*$", "", df[["Lot No"]]))
        n_tubes = suppressWarnings(as.numeric(df[["Unit(Tube)"]]))

        if (nrow(df) == 0) {
            check = "ADC list has no rows with a 'Lot No'."
        }else if (length(order_id) > 1) {
            check = paste0("More than one order in 'Lot No': ",
                           paste0(order_id, collapse=", "))
        }else if (any(duplicated(df[["Lot No"]]))) {
            check = "Duplicates found in 'Lot No'."
        }else if (any(is.na(n_tubes)) || any(n_tubes < 1) || any(n_tubes %% 1 != 0)) {
            check = "'Unit(Tube)' must be a whole number of tubes in every row."
        }else{
            check = "pass"
        }
    }

    return(check)
}

adc_rename_list = function(df) {
    keep = c(names(adc_list_columns),
             adc_list_optional[adc_list_optional %in% colnames(df)])
    df = df[,keep,drop=FALSE]
    sel = colnames(df) %in% names(adc_list_columns)
    colnames(df)[sel] = adc_list_columns[colnames(df)[sel]]
    return(df)
}
