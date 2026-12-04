adc_front_table = function(adc_folder) {
    df = data.frame("merge_date" = character(),
                    "order_id" = character(),
                    "size" = numeric(),
                    "genscript_orders" = character(),
                    stringsAsFactors = FALSE)

    fls = list.files(adc_folder,
                     pattern="-merged-sheets.csv$",
                     recursive=TRUE,
                     full.names=TRUE)

    if (length(fls)) {
        mdate = sub(".*([0-9]{4}-[0-9]{2}-[0-9]{2})-merged-sheets.csv$", "\\1", fls)
        fls = fls[rev(order(mdate))]
        mdate = rev(sort(mdate))
        oid = basename(dirname(dirname(fls)))

        keep = !duplicated(oid)
        fls = fls[keep]
        mdate = mdate[keep]
        oid = oid[keep]

        for (i in seq_along(fls)) {
            dat = read.csv(fls[i],
                           header = TRUE,
                           check.names = FALSE,
                           stringsAsFactors = FALSE,
                           colClasses = "character")

            df[i,"merge_date"] = mdate[i]
            df[i,"order_id"] = oid[i]
            df[i,"size"] = nrow(dat)
            df[i,"genscript_orders"] = paste0(sort(unique(dat[["GenScript Order"]])),
                                              collapse="|")
        }
    }

    return(df)
}
