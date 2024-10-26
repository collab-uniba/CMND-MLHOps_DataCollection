from django import forms

class CustomSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option_dict = super().create_option(
            name, value, label, selected, index, subindex=subindex, attrs=attrs
        )
        if index == 0:
            option_dict['attrs']['disabled'] = True
            option_dict['attrs']['selected'] = True
        return option_dict

class PatientCSVForm(forms.Form):
    csv_file = forms.FileField(label='Seleziona il file CSV', )
    anonymization_type = forms.ChoiceField(
        choices=[
            ('', 'Nessuna modalità selezionata'),
            ('irreversible', 'Anonimizzazione'),
            ('partial', 'Pseudonimizzazione'),
        ],
        label='Seleziona una modalità di anonimizzazione',
        widget=CustomSelect(),
        required=True,
    )


