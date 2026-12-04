adc_order_id_ui = function() {
    tags$div(
        id = "adc_order_id_div",

        textInput(
            "adc_order_id_text",
            "Enter Order ID",
            placeholder = "Enter text...",
            width = "100%"
        ),

        actionButton(inputId = "adc_submit_order_id",
                     label = "Submit",
                     class="btn-warning",
                     width = "100%")
    )
}
