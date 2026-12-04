adc_tubes = function(df, box_type="9x9") {
    dims = as.numeric(strsplit(box_type, "x")[[1]])
    per_box = dims[1] * dims[2]

    n = as.numeric(df[["Unit(Tube)"]])

    vol = rep(NA, nrow(df))
    if ("Size-Volume(ml)" %in% colnames(df)) {
        vol = df[["Size-Volume(ml)"]]
    }

    k = 0
    for (i in seq_len(nrow(df))) {
        if (k %% per_box + n[i] > per_box & n[i] <= per_box) {
            k = (k %/% per_box + 1) * per_box
        }

        slot = k + seq_len(n[i]) - 1
        k = k + n[i]
        pos = slot %% per_box

        df[i,"Box Name"] = paste0("Temp Box ", slot %/% per_box + 1, collapse=" | ")
        df[i,"Box Type"] = paste0(rep(box_type, n[i]), collapse=" | ")
        df[i,"Position"] = paste0(LETTERS[pos %/% dims[2] + 1], pos %% dims[2] + 1,
                                  collapse=" | ")

        if (is.na(vol[i]) || !nzchar(vol[i])) {
            df[i,"Volume(ml)"] = ""
        }else{
            df[i,"Volume(ml)"] = paste0(rep(vol[i], n[i]), collapse=" | ")
        }
    }

    return(df)
}
