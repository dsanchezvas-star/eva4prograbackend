from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Favorito, LecturaTemperatura, Pais

User = get_user_model()


class RegistroSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ["username", "email", "password"]

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class LecturaSerializer(serializers.ModelSerializer):
    class Meta:
        model = LecturaTemperatura
        fields = ["temperatura_c", "viento_kmh", "consultada_en"]


class TemperaturaPaisSerializer(serializers.ModelSerializer):
    """Formato liviano que consume el mapa 3D."""
    temperatura_c = serializers.FloatField(read_only=True)
    viento_kmh = serializers.FloatField(read_only=True)
    actualizada_en = serializers.DateTimeField(read_only=True)

    class Meta:
        model = Pais
        fields = ["iso2", "nombre", "capital", "latitud", "longitud",
                  "temperatura_c", "viento_kmh", "actualizada_en"]


class PaisDetalleSerializer(TemperaturaPaisSerializer):
    historial = serializers.SerializerMethodField()

    class Meta(TemperaturaPaisSerializer.Meta):
        fields = TemperaturaPaisSerializer.Meta.fields + ["historial"]

    def get_historial(self, pais):
        return LecturaSerializer(pais.lecturas.all()[:24], many=True).data


class FavoritoSerializer(serializers.ModelSerializer):
    pais = serializers.SlugRelatedField(slug_field="iso2", queryset=Pais.objects.all())
    pais_nombre = serializers.CharField(source="pais.nombre", read_only=True)

    class Meta:
        model = Favorito
        fields = ["id", "pais", "pais_nombre", "nota", "creado_en"]
        read_only_fields = ["id", "creado_en"]

    def validate_pais(self, pais):
        usuario = self.context["request"].user
        qs = Favorito.objects.filter(usuario=usuario, pais=pais)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Este país ya está en tus favoritos.")
        return pais
