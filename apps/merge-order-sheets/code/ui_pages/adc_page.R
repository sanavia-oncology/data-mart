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
                    tags$div(
                        id="adc_current_date"
                    ),

                    tags$div(id = "adc_order_id_top_div"),

                    adc_order_id_ui()
                ),

                tags$div(
                    tags$div(
                        id = "adc_main_contents"
                    )
                )
            )
        )
    )
}
