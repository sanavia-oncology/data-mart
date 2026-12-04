adc_dir_ui = tryCatch({
    dotenv::load_dot_env("~/.env_data_mart_order_upload")
    Sys.getenv("ADC_ORDERS_DIR")
}, error = function(e) {
    ""
})

adc_page = NULL

if (nzchar(adc_dir_ui)) {
    adc_page = bslib::nav_panel(
        title = "ADC Orders",
        page_banner("Merge ADC Order Sheets"),

        tags$div(
            style="height: 660px; font-size: 14px;",

            layout_sidebar(
                height = "100%",
                border_color = "rgba(227, 227, 227, 1)",
                bg = "rgba(255, 255, 255, 1)",

                sidebar = sidebar(
                    width = 250,
                    open = "open",
                    bg = "rgba(238, 238, 238, 1)",

                    tags$p(paste0("Today's date: ", Sys.Date()),
                           class="text-secondary"),

                    selectizeInput("adc_gs_orders",
                                   "GenScript order(s)",
                                   choices = NULL,
                                   multiple = TRUE,
                                   width = "100%"),

                    selectInput("adc_manufacturer",
                                "Manufacturer",
                                choices = c("WuXi XDC"),
                                width = "100%"),

                    fileInput("adc_list_file",
                              "ADC list",
                              buttonLabel = "Upload",
                              accept = c(".xlsx", ".xls"),
                              width = "100%"),

                    actionButton(inputId = "adc_preprocess",
                                 label = "Preprocess ADC list",
                                 class="btn-warning",
                                 width = "100%"),

                    tags$div(id = "adc_merge_div")
                ),

                tags$div(
                    class="row",
                    tags$div(
                        class="col",
                        tags$p("Merged ADC orders table",
                               class="h5 text-primary fw-bold"),
                        DT::dataTableOutput("adc_front_tab")
                    ),
                    tags$div(
                        class="col",
                        tags$p("ADC list preview",
                               class="h5 text-primary fw-bold"),
                        uiOutput("adc_match"),
                        DT::dataTableOutput("adc_preview")
                    )
                )
            )
        )
    )
}
